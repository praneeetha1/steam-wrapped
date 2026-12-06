# Steam Wrapped

A year in review for your Steam library!!

Try it: https://steam-wrapped-zq2l.onrender.com/


## what data it usees/ privacy 
This doesnt pull any data of youre that you put in, solely runs locally to show simplye python scripts; 


optional extras make it more accurate 
uses the config file for you gaming behavious, from your Steam folder adds family-shared games and the date you last played each game. and if needed you can uplaod the html from your pushchase histroy page, to get your spending overview;
if unsure how to upload this, dw, they are menton clearly; giving a detailed step by step in the website itself

- Your profile and game details must be set to Public for the site to read them.
- Nothing is stored. The server reads your public library, builds the result and forgets it.

## Why I made this

I know Steam Replay exists, but, I wanted to work on something fun and build my own version from scratch, with my own drawings/animations and my own take on the numbers.
This is a fan project.

## What you get

Paste your Steam profile link and the site walks you through eight screens:

1. The first game you played this year
2. How much you played: hours and number of games
3. Your taste: your top five genres, with the games behind each one
4. Your player personality, matched to a game character
5. Your top 3 games, as cards you flip over
6. Your top 5 list
7. A receipt for your year, with cost per hour
8. What to play next, based on your wishlist and your top games


# if you want to deploy locally and want to undertand the build,... 

## How it works

- **The page** is a single file, [site.html](site.html). No framework.
- **The server** is [server.py](server.py), written with Python's standard library. It keeps the Steam API key secret and asks Steam for your library and current store prices.
- **The numbers** come from [wrapped.py](wrapped.py).
- **The recommendations** come from [recommend.py](recommend.py), which compares the tags of your most-played games against a catalog of about 83,000 Steam games.

One limit worth knowing: Steam only shares lifetime playtime, not playtime per year. So "this year" means the games you last played this year, counted with their total hours.

## Run it yourself

You need Python and a free Steam Web API key from https://steamcommunity.com/dev/apikey.

1. Put the key in a file named `.env` in this folder:

   ```
   STEAM_API_KEY=your_key_here
   ```

2. Install what the server needs and start it:

   ```
   python -m venv .venv
   .venv/bin/pip install -r requirements.txt
   .venv/bin/python server.py
   ```

3. Open http://localhost:8765.

To host it, build the [Dockerfile](Dockerfile) on any service that runs containers and set `STEAM_API_KEY` as a secret there. The server reads the `PORT` setting on its own.

## Checks

```
.venv/bin/python test_edge.py
```

This runs the numbers on unusual libraries, such as one with no games played this year, to make sure the site still gives a sensible result.
