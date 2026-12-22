# The Pebble store listing

`description.txt`, the icons and the screenshots here are for the [Developer Dashboard](https://developer.repebble.com/guides/appstore-publishing/publishing-an-app/).
There's no review: a listing is live as soon as it's submitted.

- Name: Quick Reply (setup needed). Category: Notifications. Source code: this repository.
- It's [in the store](https://apps.repebble.com/3160ae8272a64c4c95c9cb3c) as **Unlisted**, which anyone with the link can install. Change it to
  **Listed** once replies from a real watch are tested. Listed apps are also copied to archive.org.
- Upload `quick-reply.pbw` from the latest release. Never upload one built with a pairing code in `src/pkjs/defaults.js`.

For later versions: `pebble publish --pbw quick-reply.pbw --screenshots store/gabbro_1_message.png …`
