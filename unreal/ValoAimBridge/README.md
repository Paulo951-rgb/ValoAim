# ValoAimBridge (Unreal Engine 5)

Reference native integration for `valoaim.game.v2`. **This plugin has not been
compiled or executed in a real Unreal project in this build.** It is a complete
source-level implementation of the documented contract; treat it as the starting
point that must be compiled and validated on your game.

## What it provides

| File | Responsibility |
|---|---|
| `ValoAimTypes.h` | target, weapon and camera structs |
| `ValoAimTargetProvider.h` | `IValoAimTargetProvider` (targets, training state, camera) and `IValoAimWeaponUser` (normal fire path) |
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
   one of the eight supported names, `Team`, `bIsEnemy`, `bIsBot`, and
   `HeadSocketName` to the head bone/socket.
3. Implement `IValoAimTargetProvider` on the game mode, training manager or
   player controller:
   - `GetValoAimTargets`: iterate your bots, call `BuildTargetData(PlayerController, Out)`
     for each, append valid entries.
   - `IsTrainingRangeActive` / `IsTrainingRangeAuthorized`: return the training
     mode and the explicit player authorization. Both must be true for aim/fire.
   - `GetValoAimCamera`: viewport size, horizontal/vertical FOV, crosshair pixels.
4. Implement `IValoAimWeaponUser` on the player character/weapon:
   - `TryValoAimFire` must call your **normal** weapon fire function and return
     whether a shot was fired. Re-check ammo, reload, cadence and damage there.
   - `GetValoAimWeaponState` returns the real state.
5. Add `UValoAimAimAssistComponent` to the player controller. Set
   `bExternalControl = true` when the Python application drives the correction.
   Keep `bRequireTraining = true`.
6. Add `UValoAimTrainingFireComponent` to the player controller only if you want
   the game to decide fire autonomously. For the Python-driven path, the bridge
   calls `TryValoAimFire` directly after validating the target.
7. Configure `UValoAimBridgeSubsystem` (GameInstance subsystem):
   - `Port` (default 7777), `Token` (required), `bAutoStart`.
   - Configure the engine HTTP server to bind loopback only, for example in
     `DefaultEngine.ini` set the `HttpServer` listeners to `127.0.0.1:<Port>`.
     `FHttpServerModule` owns the bind address; the plugin cannot override it.
   - Do not expose the port through a firewall or port forward.
8. Set the same token in ValoAim's advanced settings.

## Security properties

- the Python client refuses non-loopback endpoints unless explicitly allowed;
- the Unreal server must be configured to bind `127.0.0.1` (engine setting);
- bearer token required; empty token refuses to start;
- session id issued by `/hello`, required on every other route;
- aim/fire refused unless training is active **and** authorized;
- target must exist, be alive, enemy and visible;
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
