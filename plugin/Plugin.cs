using System;
using System.Collections;
using System.IO;
using System.Text;
using BepInEx;
using BepInEx.Logging;
using BepInEx.Unity.IL2CPP;
using BepInEx.Unity.IL2CPP.Utils;
using Il2CppInterop.Runtime.Injection;
using LB.PRJ0505.Batenkaitos1;
using UnityEngine;

namespace MagnusTimer;

// The live-memory approach (Harmony-patching the UI to mutate MagnusData in place)
// never worked reliably: the objects reachable through the stock/quest screens turn
// out to be rebuilt from the save data each refresh, so edits never stuck. What
// actually works is editing the save file directly (see the companion Python tool),
// once you know each Magnus's evolution target and threshold. This plugin's only
// job now is to dump that recipe table - MagnusLogicUtil.getMagnusRom(id) for every
// plausible id - to a JSON file the save-editor tool can read, so it doesn't need
// the game running to know what's evolvable.
[BepInPlugin(PluginGuid, PluginName, PluginVersion)]
public class Plugin : BasePlugin
{
    public const string PluginGuid = "io.github.magnusevolver.magnustimer";
    public const string PluginName = "MagnusTimer";
    public const string PluginVersion = "0.4.0";

    internal static ManualLogSource Logger = null!;

    public override void Load()
    {
        Logger = base.Log;

        // getMagnusRom returns nothing usable this early - the game's own data
        // tables aren't populated yet at plugin Load() time. Awake() fires
        // reliably on injected components (see MagnusTimer's earlier history),
        // so delay the dump a few hundred frames via a coroutine instead.
        ClassInjector.RegisterTypeInIl2Cpp<DumpDelay>();
        var host = new GameObject(nameof(MagnusTimer)) { hideFlags = HideFlags.HideAndDontSave };
        host.AddComponent<DumpDelay>();
    }

    internal static void DumpEvolutionRecipes()
    {
        var sb = new StringBuilder();
        sb.Append("[\n");
        var first = true;
        var found = 0;

        // Quest Magnus seen so far live in the 1150-1199 range and card Magnus
        // start much lower - 4000 comfortably covers both games' known ID space.
        for (short id = 1; id < 4000; id++)
        {
            MagnusRom? rom;
            try
            {
                rom = MagnusLogicUtil.getMagnusRom(id);
            }
            catch
            {
                continue;
            }

            if (rom == null)
            {
                continue;
            }

            // Quest Magnus (sortCategory==250) are tracked via SystemData.gQCard, a
            // small fixed-size array - some genuinely don't evolve at all (their
            // rom's snTimeChangeMagnusNo is legitimately 0, e.g. "Family Tree").
            // Include them anyway so the save-editor tool can still recognize and
            // display them (just not offer to evolve them) - excluding them here
            // would make them silently vanish from detection entirely. Non-quest
            // ids with no evolution rule are still skipped; there are thousands of
            // them and none are actionable.
            var isQuest = rom.ucSortCategory == 250;
            if (!isQuest && rom.snTimeChangeMagnusNo == 0)
            {
                continue;
            }

            if (!first)
            {
                sb.Append(",\n");
            }

            first = false;
            sb.Append("  {");
            sb.Append($"\"id\": {id}, ");
            sb.Append($"\"name\": {JsonString(SafeName(id))}, ");
            sb.Append($"\"targetId\": {rom.snTimeChangeMagnusNo}, ");
            sb.Append($"\"targetName\": {JsonString(SafeName(rom.snTimeChangeMagnusNo))}, ");
            sb.Append($"\"thresholdSeconds\": {rom.unTimeChangeSecLimit}, ");
            sb.Append($"\"category\": {rom.ucCategory}, ");
            sb.Append($"\"sortCategory\": {rom.ucSortCategory}, ");
            sb.Append($"\"deck\": {rom.ucDeck}");
            sb.Append('}');
            found++;
        }

        sb.Append("\n]\n");

        var dir = Path.GetDirectoryName(typeof(Plugin).Assembly.Location)!;
        var path = Path.Combine(dir, "evolution_recipes.json");
        File.WriteAllText(path, sb.ToString());
        Logger.LogInfo($"{PluginName} {PluginVersion}: dumped {found} evolution recipe(s) to {path}");
    }

    private static string SafeName(short id)
    {
        try
        {
            return MagnusLogicUtil.MGGetName(id);
        }
        catch
        {
            return $"MGN_{id}";
        }
    }

    private static string JsonString(string s) => "\"" + s.Replace("\\", "\\\\").Replace("\"", "\\\"") + "\"";
}

public class DumpDelay : MonoBehaviour
{
    public DumpDelay(IntPtr ptr) : base(ptr)
    {
    }

    private void Awake()
    {
        this.StartCoroutine(WaitThenDump());
    }

    private IEnumerator WaitThenDump()
    {
        for (var frame = 0; frame < 300; frame++)
        {
            yield return null;
        }

        Plugin.DumpEvolutionRecipes();
    }
}
