# ValoAimBridge (Unreal Engine 5)

Reference native integration for `valoaim.game.v2`. **This plugin has not been
compiled or executed in a real Unreal project in this build.** It is a complete
source-level implementation of the documented contract; treat it as the starting
point that must be compiled and validated on your game.

## What it provides

| File | Responsibility |
|---|---|
| `ValoAimTypes.h` | target, weapon and camera structs |
| `ValoAimTargetProvider.h` | `IValoAimTargetProvider` (targets, training state, camera, player state) and `IValoAimWeaponUser` (normal fire path) |
| `ValoAimTargetComponent.*` | per-actor identity, head socket, screen box, visibility trace |
| `ValoAimAimAssistComponent.*` | bounded progressive camera correction via `SetControlRotation`; external-control mode for the Python decision layer |
| `ValoAimTrainingFireComponent.*` | autonomous training fire that calls `IValoAimWeaponUser::TryValoAimFire` |
| `ValoAimBridgeSubsystem.*` | loopback HTTP server for `/valoaim/v2/{hello,state,aim,fire,health}`, bearer token, session, rate limit |
| `ValoAimDebugComponent.*` | debug draw of targets and heads |

No memory reading, no process injection, no virtual mouse driver, no anti-cheat
bypass. Aim and fire exist only inside the game's own actor/weapon code.

## Exact game-side changes required

1. Add the plugin to `Plugins/ValoAimBridge` and enable it.
2. Add `UValoAimTargetComponent` to every bot/character that may be targeted.
   Set `ActorId` to the game's stable actor/player-state id, `CharacterName` to
   one of the eight supported names, `Team`, `bIsEnemy`, `bIsBot`, `bAlive`, and
   `HeadSocketName` to the head bone/socket. The C++ defaults are deliberately
   dead / non-enemy / non-bot: a misconfigured component is never assisted.
3. Implement `IValoAimTargetProvider` on the game mode, training manager or
   player controller:
   - `GetValoAimTargets`: iterate your bots, call `BuildTargetData(PlayerController, Out)`
     for each, append valid entries.
   - `IsTrainingRangeActive` / `IsTrainingRangeAuthorized`: return the training
     mode and the explicit player authorization. Both must be true for aim/fire.
   - `GetValoAimCamera`: viewport size, horizontal/vertical FOV, crosshair pixels.
   - Set `bHasDistance` and `DistanceMeters` only when the game can measure the
     distance. The bridge sends JSON `null` otherwise, and ValoAim refuses to
     assist or fire without an authoritative distance.
   - `GetValoAimPlayerState`: authoritative player life state and team. The
     default is dead; do not return a guessed value.
4. Implement `IValoAimWeaponUser` on the player character/weapon:
   - `TryValoAimFire` must call your **normal** weapon fire function and return
     whether a shot was fired. Re-check ammo, reload, cadence and damage there.
   - `GetValoAimWeaponState` returns the real state.
5. Add `UValoAimAimAssistComponent` to the player controller. Set
   `bEnabled = true`, `bExternalControl = true` when the Python application
   drives the correction. Keep `bRequireTraining = true`. The component is
   disabled by default.
6. Add `UValoAimTrainingFireComponent` to the player controller only if you want
   the game to decide fire autonomously, and set `bEnabled = true` explicitly.
   It is disabled by default. For the Python-driven path, the bridge calls
   `TryValoAimFire` directly after validating the target. The component and
   bridge both require an alive player, a live enemy bot, a reliable head and an
   active/authorized training range.
7. Configure `UValoAimBridgeSubsystem` (GameInstance subsystem):
   - `Port` (default 7777), `Token` (required), `bAutoStart`.
   - Configure the engine HTTP server to bind loopback only. `FHttpServerModule`
     reads `[HTTPServer.Listeners]` from `DefaultEngine.ini`; its default bind
     address is `any`, so this step is mandatory. For example:
     ```ini
     [HTTPServer.Listeners]
     DefaultBindAddress=127.0.0.1
     ListenerOverrides=(Port=7777,BindAddress=127.0.0.1)
     ```
     `FHttpServerModule` owns the bind address; the plugin cannot override it.
     Verify with `netstat -ano | findstr :7777` that the socket is bound to
     `127.0.0.1`, not `0.0.0.0`.
   - Do not expose the port through a firewall or port forward.
8. Set the same token in ValoAim's advanced settings.

## Security properties

- the Python client refuses non-loopback endpoints unless explicitly allowed;
- the Unreal server must be configured to bind `127.0.0.1` (engine setting);
- bearer token required; empty token refuses to start;
- session id issued by `/hello`, required on every other route;
- aim/fire refused unless training is active **and** authorized;
- target must exist, be alive, enemy, **bot** and visible;
- commands carry `command_seq`, `timestamp` and `ttl_ms`; duplicates,
  out-of-order and expired commands are refused;
- `/hello` reports `last_command_seq`, so a reconnecting client continues the
  sequence instead of being rejected as a duplicate;
- the HTTP handler waits for the game thread up to `GameThreadTimeoutSeconds`
  when the work has not started; if the game thread is already executing the
  command, the handler waits for completion rather than returning a timeout and
  allowing a late command. A permanently stuck game thread can therefore delay
  the HTTP response; this is a documented limitation, not a hidden timeout;
- aim magnitude and rate are clamped by the game;
- fire goes through the game's normal weapon path;
- no token is logged.

## Validation status

- Not compiled in this repository.
- Not executed inside a real Unreal game.
- The Python side is tested against the protocol simulator in
  `src/valoaim/game/simulator.py`; that proves the wire contract, not the plugin.
- After integrating, run `python -m valoaim check --endpoint http://127.0.0.1:7777 --token <token>`
  and then the GUI against the real game.
