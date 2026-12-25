# The Pebble store listing

`description.txt`, the icons, banners and screenshots here are for the [Developer Dashboard](https://developer.repebble.com/guides/appstore-publishing/publishing-an-app/).
There's no review: a listing is live as soon as it's submitted.

- Name: Quick Reply. Category: Notifications. Source code: this repository.
- It's [in the store](https://apps.repebble.com/3160ae8272a64c4c95c9cb3c) as **Listed**. Listed apps are also copied to archive.org.
- Upload `quick-reply.pbw` from the latest release. Never upload one built with a pairing code in `src/pkjs/defaults.js`.

For later versions: `pebble publish --pbw quick-reply.pbw --screenshots store/emery_0_demo.gif …`. Add `--replace-screenshots`
and name every picture to replace them all.

The Pebble app uses the first picture for somebody's own watch as the app's icon. So the demo GIFs come first, and on the Round 2 a
Time 2 on a clear square comes before the round one. They, and the pictures, are from the emulator with made-up messages. The Round 2 demo
starts on [Timeless](https://github.com/BananaAficionado/timeless-watchface).
