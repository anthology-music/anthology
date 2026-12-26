// Runs in the app's own page, so under its origin and Content Security Policy: plays and seeks in
// every audio file of the file service and shows its cover, as the player and the interface will.
// Injected by the proof (proof.rs); tools/desktop-check/proof.py judges the result.
// eslint-disable-next-line @typescript-eslint/no-unused-vars -- called by proof.rs
async function proofPlay({ audio, cover, canary }) {
  const LIMIT = 20000;
  const SEEK_TO = 40;

  const until = (done, what) =>
    new Promise((resolve, reject) => {
      const started = Date.now();
      const look = () => {
        if (done()) resolve();
        else if (Date.now() - started > LIMIT) reject(new Error(`timed out: ${what}`));
        else setTimeout(look, 100);
      };
      look();
    });
  const limited = (promise, what) =>
    Promise.race([
      promise,
      new Promise((_, reject) => setTimeout(() => reject(new Error(`timed out: ${what}`)), LIMIT)),
    ]);

  const play = async (url) => {
    const element = new Audio();
    const result = { advanced: 0, landed: null, after: null, duration: null };
    element.preload = 'auto';
    element.src = url;
    try {
      await limited(element.play(), 'play');
      await until(
        () => element.currentTime > 1.5 || element.error,
        'the position does not advance',
      );
      result.advanced = element.currentTime;
      result.duration = Number.isFinite(element.duration) ? element.duration : null;
      const seeked = new Promise((resolve) =>
        element.addEventListener('seeked', resolve, { once: true }),
      );
      element.currentTime = SEEK_TO;
      await limited(seeked, 'the seek');
      result.landed = element.currentTime;
      await until(
        () => element.currentTime > SEEK_TO + 1.5 || element.error,
        'the position does not advance after the seek',
      );
      result.after = element.currentTime;
    } catch (error) {
      result.failure = `${String(error)} (position ${element.currentTime}, state ${element.readyState})`;
    }
    result.error = element.error ? `${element.error.code} ${element.error.message}` : null;
    element.pause();
    element.removeAttribute('src');
    element.load();
    return result;
  };

  // The size of the picture, or zero if it cannot be shown.
  const show = (url) =>
    limited(
      new Promise((resolve) => {
        const image = new Image();
        image.onload = () => resolve([image.naturalWidth, image.naturalHeight]);
        image.onerror = () => resolve([0, 0]);
        image.src = url;
      }),
      'the picture',
    ).catch(() => [0, 0]);

  // A request to a host that does not exist: it arrives only at a proxy, and shows that the web
  // engine uses the one that is configured.
  if (canary) await show(canary);

  const played = {};
  for (const [name, url] of Object.entries(audio)) played[name] = await play(url);
  return { done: true, audio: played, cover: await show(cover) };
}
