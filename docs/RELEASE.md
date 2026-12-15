# Grandline release checklist

The supported target is a private Mac game with trusted guests on the same network. Public distribution requires a separate release decision.

| Area | Acceptance check | Scope and remaining work |
| --- | --- | --- |
| First game | Complete the guided game, then a full practice match from the Play screen. | The lesson uses a fixed seed. Test with a first-time player before broad release. |
| Recovery | Restart midway through a solo match and compare the board, prompt and outcome. Interrupt a shared engine with two active tables. | A worker restart can recover active games while the host process survives. A host shutdown ends multiplayer. |
| Multiplayer | Complete automatic and private matches, disconnect, resume, concede, verify results from both seats and accept a mutual rematch. | One shared server. No hosted accounts, public rating authority, global queue or persistent friend graph. |
| Collection | Check all starter decks and constructed lists in the library. Filter by color, search a late starter and edit a copy. | Ownership is local. Collection-only cards remain outside playable decks. |
| Voyage | Check a daily swap, period rollover, reward claims after reload and a ranked result received while away from the duel. | Local calendar and progress. No cloud synchronization or competitive integrity guarantees. |
| Roster | Compare every series and restriction against both active file hashes. Replay fixtures offline. Verify supported additions, inspect conflicts and exercise rollback. | Operator approval remains necessary. Effects, missing art and release dates require review. |
| Maintenance | Verify the running catalog, engine status, roster ID, last check and worker recovery in Maintenance and MCP. | MCP is read-only. No external monitoring service or system daemon. |
| Release | Run the fast and full checks, Python and browser suites, then check the assembled app against the checkout. Keep backups. Verify both installed launch paths and active roster. | The app needs an existing Python interpreter. A signed private build is not a public installer. |
| Devices | Test the narrow Safari landscape viewport, portrait rotation, keyboard navigation, touch drag and reduced motion. | Simulator and browser results do not establish hardware frame rate, battery life or real device connectivity. |
| Distribution | Inventory assets, provenance and permissions before publishing any bundle or hosted service. Validate developer signing, notarization, upgrades and clean-machine onboarding. | No public release is approved by these tests. |
