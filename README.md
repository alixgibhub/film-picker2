# Film picker

Tinder-style picker for the Antwerp arthouse programme (Cinema Cartoon's, Lumière Antwerpen, De Cinema).
Swipe through the films, pick screenings, add them to Google Calendar or download an .ics, copy a WhatsApp summary.

- `index.html` — the app (no build step). Swipes and picks are stored in the browser only.
- `films.json` — the current programme. Replace it to update the app.

## films.json format

An array of films:

```
{ id, title, director, country, year, runtime, genre, cast, synopsis,
  section: "New release" | "Classic & repertory" | "Series" | "Special event",
  badges: [..], imdbUrl, trailerUrl (YouTube link — plays in the card),
  cinemaUrl, posterUrl,
  screenings: [{ date: "YYYY-MM-DD", time: "HH:MM", cinema: "Cartoon's" | "Lumière" | "De Cinema", note?, soldOut? }] }
```

Refresh: `.github/workflows/update.yml` runs `scripts/update.py` every morning (and on demand from the Actions tab → Refresh programme → Run workflow). It rebuilds the screenings for today + 14 days from Cartoon's, Lumière, De Cinema and UGC Antwerpen, keeping every other detail already in films.json. Kinepolis isn't included because its website blocks automated visits. A twice-monthly Claude task fills in missing directors, IMDb links, trailers and cast.

Sources each round: cinemacartoons.be/agenda-cinema-cartoons/, lumiere-antwerpen.be/agenda-lumiere-antwerpen/,
decinema.be/aanbod/ (pages 1–3), film pages for details/posters, IMDb for links/cast, official YouTube trailers.
