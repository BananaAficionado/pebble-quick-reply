# The Pebble store listing

`description.txt`, the icons and the screenshots here are for the [Developer Dashboard](https://developer.repebble.com/guides/appstore-publishing/publishing-an-app/).
There's no review: a listing is live as soon as it's submitted.

- Name: Quick Reply (setup needed). Category: Notifications. Source code: this repository.
- Start as **Unlisted**, which anyone with the link can install, and change it to **Listed** once that works.
- Upload `quick-reply.pbw` from the latest release. Never upload one built with a pairing code in `src/pkjs/defaults.js`.

For later versions: `pebble publish --pbw quick-reply.pbw --screenshots store/gabbro_1_message.png …`
