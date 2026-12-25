# AirmaiDX

<img src="docs/assets/airmaidx-icon.png" alt="AirmaiDX logo: a laptop and a rhythm-game controller" width="128" height="128">

AirmaiDX is a macOS launcher for rhythm-game installations you already have. It opens the folder you select, including folders on an external SSD, and keeps the compatibility environment and diagnostics on your Mac.

- Set the game’s display mode and render resolution independently.
- Use a mouse or a supported controller. Input support varies by controller and game version.
- Browse songs, preview charts, and manage supported chart data in your local library.
- Use your iPhone as a card reader with [Airmai Card](#airmai-card-for-iphone).

## Install

Download the DMG from [Releases](https://github.com/finnoscar/AirmaiDX/releases). Drag AirmaiDX into Applications, open it, and select your game folder. The first setup asks before downloading Wine, DXMT, and the Visual C++ runtime directly from their publishers. Allow about 444 MB of downloads, plus disk space for the installed runtime and per-game environment.

The preview requires an Apple silicon Mac, macOS 15 or later, and Rosetta 2 for the Windows runtime. The DMG is ad hoc signed and is not notarized. If macOS blocks a verified copy, see [Apple’s instructions for opening apps from outside the App Store](https://support.apple.com/102445).

AirmaiDX does not provide game files, accounts, machine credentials, or game services. Bring an installation you are authorized to use. This is an independent project and is not affiliated with SEGA.

## Game camera on Mac

In **Input & Controller → Camera**, choose a **Player Camera** for photos. The **QR Code Camera** uses the same device by default. For games that support scanning, you can select a second camera. To use a phone, connect it as a Mac camera first and click **Refresh Devices**. Click **Preview for 10 Seconds** beside either camera to check the picture and grant camera access.

Turn on **Enable in Game** and keep AirmaiDX open while playing. Camera choices and the switch are saved for each game. The switch is off by default. AirmaiDX sends video locally without recording sound or saving images. The game and its mods may save or upload photos. **Stop Camera** ends sharing until the next launch.

## Window size on Mac

Choose a preset or **Custom** under **Game Rendering Resolution**. Turn off **Fill Selected Display** to set **Window Scale**. At 0.75×, a 1000 × 1500 scene uses a 750 × 1125 pixel window. If the window would extend beyond the usable desktop, AirmaiDX scales it down to fit. You can move the window. To change its size, save a new scale and restart the game.

## Airmai Card for iPhone

Airmai Card turns your iPhone into a card reader for AirmaiDX. [Join the Airmai Card beta on TestFlight](https://testflight.apple.com/join/9TUNCCcU).

- Read supported Aime cards using your iPhone’s NFC reader.
- Scan the printed 20-digit access code with the camera, or enter it manually.
- Save cards on your iPhone and use a saved card in the running game with one tap.

To set it up, connect both devices to the same local network. In AirmaiDX, open **iPhone Card Reader** and click **Generate pairing code**. Open the **Mac** tab in Airmai Card, select your Mac, and enter the six-digit code. On your Mac, select your game, turn on **Use iPhone as card reader**, and restart the game.

Requires iOS 17 or later and AirmaiDX 0.2.13 or later. NFC scanning requires a compatible iPhone and card.

## Development

See [Architecture](docs/ARCHITECTURE.md), [Build and test](docs/BUILDING.md), and [Third-party notices](docs/THIRD_PARTY_NOTICES.md).

AirmaiDX source is available under the [MIT License](LICENSE). Third-party components retain their own licenses. The project name and artwork identify the project and do not imply endorsement by another party.
