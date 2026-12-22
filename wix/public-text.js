export const getLineups = webMethod(Permissions.SiteMember, latest);

const NAMES = { ARS: "Arsenal", AVL: "Aston Villa", BHA: "Brighton", BOU: "Bournemouth", BRF: "Brentford", CHE: "Chelsea", COV: "Coventry City",
  CRY: "Crystal Palace", EVE: "Everton", FUL: "Fulham", HUL: "Hull City", IPS: "Ipswich Town", LEE: "Leeds United", LIV: "Liverpool", MCI: "Man City",
  MUN: "Man United", NEW: "Newcastle", NOT: "Nottingham Forest", SUN: "Sunderland", TOT: "Tottenham" };
const esc = s => String(s).replace(/[&<>"]/g, c => "&#" + c.charCodeAt(0) + ";");
const people = l => l.map(m => esc(m.name) + (m.why ? ` (${esc(m.why.replace(/\.$/, ""))})` : "")).join(", ");

// the free part as real text, so search engines and AI assistants can read it
export const getPublicText = webMethod(Permissions.Anyone, async () => {
  const d = await latest(), gw = "Gameweek " + d.gameweek;
  const day = d.updated && new Date(d.updated).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });
  const clubs = Object.keys(NAMES).sort((a, b) => NAMES[a].localeCompare(NAMES[b])).map(c => {
    const game = d.next && d.next[c], news = d.news && (d.news[c] || {}), out = [];
    out.push(`<h2>${NAMES[c]} ${FREE.includes(c) ? "predicted lineup" : "team news"}, ${gw}</h2>`);
    if (game) out.push(`<p>Next match: ${esc(game)}</p>`);
    if (FREE.includes(c)) {
      const mine = d.rows.filter(r => r.team === c), t = place(mine, d.book, c, (mine.find(r => r.formation) || {}).formation);
      if (t) {
        let i = 0;
        const rows = linesOf(t.formation).map(n => t.xi.slice(i, i += n).map(p => esc(p.name)).join(", "));
        out.push(`<p>Formation: ${t.formation}</p>`, `<p>Goalkeeper: ${rows[0]}</p>`, `<p>Defence: ${rows[1]}</p>`,
          `<p>Midfield: ${rows.slice(2, -1).join(", ")}</p>`, `<p>Attack: ${rows[rows.length - 1]}</p>`);
      }
    }
    if (news) out.push(`<p>Out: ${people(news.out || []) || "none"}</p>`, `<p>Doubts: ${people(news.doubt || []) || "none"}</p>`,
      ...(news.banned ? [`<p>Suspended: ${people(news.banned)}</p>`] : []));
    return out.join("");
  });
  const names = FREE.map(c => NAMES[c]), list = names.slice(0, -1).join(", ") + " and " + names[names.length - 1];
  const title = `Premier League Predicted Lineups, ${gw} | The Draft Society`;
  const description = `Predicted lineups for ${list} in Premier League ${gw}, plus injuries, doubts and suspensions for all 20 clubs.`;
  return {
    title, description,
    html: `<h1>Premier League predicted lineups, ${gw}</h1><p>${esc(description)}${day ? ` Last updated ${day}.` : ""}</p><p><a href="https://www.thedraftsociety.com/predicted-lineups">See all 20 predicted lineups on the pitch</a></p>` + clubs.join(""),
    data: { "@context": "https://schema.org", "@type": "WebPage", name: title, description, ...(d.updated ? { dateModified: d.updated } : {}) }
  };
});
