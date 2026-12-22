// Page code of the Predicted Lineups page. #lineups is the HTML embed, #xi a Collapsible Text element.
// onReady waits for the text, so it is in the page that search engines are sent.
import { getLineups, getPublicText } from "backend/lineups.web";
import wixSeoFrontend from "wix-seo-frontend";

$w.onReady(async () => {
  let data = null;
  const send = () => { if (data) $w("#lineups").postMessage(data); };
  $w("#lineups").onMessage(e => { if (e.data && e.data.type === "tds-lineups-ready") send(); });
  getLineups().then(d => { data = d; send(); }).catch(e => console.error(e));
  try {
    const t = await getPublicText();
    $w("#xi").text = t.text;
    await Promise.all([wixSeoFrontend.setTitle(t.title), wixSeoFrontend.setMetaTags([{ name: "description", content: t.description }]),
      wixSeoFrontend.setStructuredData([t.data])]);
  } catch (e) { console.error(e); }
});
