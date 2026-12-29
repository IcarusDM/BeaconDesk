# BeaconDesk

BeaconDesk answers three questions: what is transmitting now, have we seen it before, and what evidence connects those readings?

It records what radios a Windows PC and a paired Pixel phone can hear (Bluetooth, Wi-Fi, LAN and GPS), keeps the history in a local SQLite database and shows it on a dashboard served only to that PC.

## What it does

- Lists what is nearby, with signal history kept separately for each receiver.
- Lets you name a device, and link or unlink radio addresses without rewriting the original readings.
- Draws a survey map from a GPS walk, with the uncertainty of every estimate shown.

## What it does not claim

Signal strength, names and vendor fields are clues. They do not prove who owns a device or exactly where it is. Silent devices and rotating addresses limit what can be heard.

## Privacy

Readings stay on your PC. The map downloads imagery tiles when online, and the tile numbers reveal the approximate area being viewed.

## Read next

- [Vision](../VISION.md)
- [Windows guide](../README.md)
- [Map evidence](../MAP.md)
