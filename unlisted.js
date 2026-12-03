/* =========================================================================
   Shared renderer for the "unlisted spots" pages.
   -------------------------------------------------------------------------
   An unlisted page loads (in this order):
     1. its data file  (defines MAP_TITLE and PLACES, same shape as the maps)
     2. this file (unlisted.js)

   Every PLACES entry here has null coordinates (that's why it's unlisted).
   This renders each as a thumbnail tile linking to the video. To map one,
   move its line from <slug>-unlisted.js into <slug>.js and fill in lat/lng.
   ========================================================================= */

(function () {
  const places = (typeof PLACES !== "undefined") ? PLACES : [];
  const baseTitle = (typeof MAP_TITLE !== "undefined") ? MAP_TITLE : "Unlisted";
  const pageTitle = baseTitle + " - unlisted spots";
  document.title = pageTitle;

  // Derive sibling page names from this page's filename (<slug>-unlisted.html).
  const file = location.pathname.split("/").pop() || "";
  const slug = file.replace(/-unlisted\.html$/, "").replace(/\.html$/, "");
  const mapFile = (slug || "index") + ".html";

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"]/g, (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  }

  // "2026-11-15" -> "15 Nov 2026".
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  function fmtDate(iso) {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso || ""));
    if (!m) return iso || "";
    return parseInt(m[3], 10) + " " + MONTHS[parseInt(m[2], 10) - 1] + " " + m[1];
  }

  // 11-char video id from a URL or a bare id.
  function videoId(input) {
    if (!input) return "";
    input = String(input).trim();
    if (/^[A-Za-z0-9_-]{11}$/.test(input)) return input;
    const m = input.match(/(?:v=|\/embed\/|youtu\.be\/|\/shorts\/)([A-Za-z0-9_-]{11})/);
    return m ? m[1] : "";
  }

  const nav =
    '<nav class="nav"><a href="index.html">&larr; All maps</a> &middot; ' +
    '<a href="' + esc(mapFile) + '">Map</a> &middot; ' +
    '<a href="' + esc(file) + '">Unlisted spots</a></nav>';

  const summary =
    '<div class="summary">' + places.length + ' video(s) with no location to map: ' +
    'no shareable pin, and no place named in the title to fall back on.</div>';

  const tiles = places.map((p) => {
    const id = videoId(p.video);
    const thumb = id
      ? '<img src="https://img.youtube.com/vi/' + id + '/hqdefault.jpg" alt="" loading="lazy" ' +
        'onerror="this.style.display=\'none\'" />'
      : "";
    const url = esc(p.video || "#");
    const when = p.date ? '<span class="when">' + esc(fmtDate(p.date)) + "</span>" : "";
    return '<a class="tile" href="' + url + '" target="_blank" rel="noopener">' +
           '<span class="thumb">' + thumb + '<span class="play"></span></span>' +
           '<span class="cap">' + esc(p.title || "") + when + "</span></a>";
  }).join("");

  const root = document.getElementById("report") || document.body;
  root.innerHTML = nav + "<h1>" + esc(pageTitle) + "</h1>" + summary +
                   '<div class="grid">' + tiles + "</div>";
})();
