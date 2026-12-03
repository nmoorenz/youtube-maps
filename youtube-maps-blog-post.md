---
title: YouTube Maps
author: Nathan Moore
date: '2026-11-19'
slug: []
categories:
  - Code
tags: []
draft: true
image: ''
showonlyimage: false
---

Putting YouTube videos on a map, where each one happened.

<!--more-->

> Built with AI-assisted development: the design, code, and infrastructure were worked out in conversation with an AI assistant, which wrote most of the code and talked through the trade-offs, with a human directing the decisions and reviewing every change.

[YouTube Maps](https://youtube-maps.nmoore.nz) turns a YouTube channel into a map. Each video becomes a marker at the place it is about, shown as the video's own thumbnail; click the thumbnail and the video opens. A lot of channels are really a tour of somewhere without ever drawing the map, and this draws it.

There are two maps so far. One is a ramen and noodle channel, each shop pinned across Japan. The other is Time Team, the archaeology series, each dig placed where it was dug.

This is a writeup of what it is, the choices behind it, and how it's built.

## The site

The home page is a grid of maps. Open one and the channel's videos are spread across the map as thumbnails; hover a marker for the title, the place, and (for Time Team) the series and episode; click it to watch. There is no account, no feed, and no map tiles to pay for.

![](/img/portfolio/youtube-maps-timeteam.png){width="70%"}

## Architecture

The whole thing is static files on Netlify, with no backend. The map is Leaflet drawing OpenStreetMap tiles, which needs no API key. The rendering logic lives once in a shared `map.js`, so each channel page is tiny: it loads the shared style and renderer, and a single data file of its own. That data file is just a title and a list of places, each with a video and a latitude and longitude. Adding a channel is adding one data file.

Changing the look, the hover labels, or the search means editing the one shared file, and every map changes with it.

## Finding the locations

The hard part is never the map. It is working out where each video belongs, and the two channels need two different answers.

The noodle channel keeps its addresses in the video descriptions, so a script reads the descriptions, pulls out the shop and address, and geocodes each one to coordinates. The map is built from the channel itself.

Time Team does not. Instead the list of episodes, with locations, lives on Wikipedia, and most entries there carry the dig's coordinates already. So for Time Team the Wikipedia episode list is the authoritative basis, and the channel's videos are matched onto it rather than the other way around.

## Time Team and Wikipedia

Matching is done on series and episode first, which is reliable, and falls back to comparing titles when it has to. The episode list is the spine: an episode that has coordinates but no matching video still appears, as a plain pin rather than a thumbnail, so the map shows every dig even before its video turns up.

The two titles rarely agree. Wikipedia calls an episode "Not a Blot on the Landscape"; YouTube calls the same thing "The Lost Village Beneath Castle Howard - Unearthing Henderskelf's Secrets". The map keeps both, and the search box reads both, so looking for "Henderskelf" or "village" finds the dig even though neither word is in the real episode title.

## Coverage and re-uploads

Treating the episode list as the source of truth makes two reports fall out of it.

The first is coverage: of every released episode, which ones have been found on the channel and which are still missing. The second comes from a quirk of the Time Team channel, which re-posts the same episodes often, as full versions, clips, and re-uploads. A second report lists every video newest first with a count of how many times that episode had already been posted, which sorts the genuinely new episodes from the re-releases near the top of the feed.

## Keeping it current

New episodes keep appearing, so updating is one command. It refreshes the episode list from Wikipedia, pulls any new uploads, rematches, rebuilds the map, and regenerates both reports. Rerunning it is safe: coordinates and titles already set by hand are kept, and only genuinely new things are added.

## In short

YouTube Maps reads a channel, works out where each video belongs, and pins it there. For one channel the places come from the descriptions; for the other they come from Wikipedia and the videos are matched to them. Either way the output is the same: a map of a channel, and a thumbnail you can click.
