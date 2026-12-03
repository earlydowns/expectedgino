// expectedgino.com Worker.
// fetch: the site is static; every request is served from site/ (assets).
// scheduled: Cloudflare cron (reliable, unlike GitHub's scheduler) asks GitHub to run the
// refresh workflow. Needs a Worker secret GITHUB_TOKEN: a fine-grained token limited to
// earlydowns/expectedgino with "Actions: Read and write".
const REPO = "earlydowns/expectedgino";
const WORKFLOW = "refresh.yml";

export default {
  async fetch(request, env) {
    return env.ASSETS.fetch(request);
  },
  async scheduled(event, env, ctx) {
    if (!env.GITHUB_TOKEN) {
      console.log("GITHUB_TOKEN secret not set; skipping refresh trigger");
      return;
    }
    const res = await fetch(`https://api.github.com/repos/${REPO}/actions/workflows/${WORKFLOW}/dispatches`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${env.GITHUB_TOKEN}`,
        Accept: "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "expectedgino-cron",
      },
      body: JSON.stringify({ ref: "main" }),
    });
    // 204 = accepted. Anything else is logged (Worker > Logs in the Cloudflare dashboard).
    console.log(`cron ${event.cron}: GitHub dispatch -> ${res.status}${res.ok ? "" : " " + (await res.text())}`);
  },
};
