"""
SURV727 Final Project: Online Public Discussion of Vision 2030
Script 1: Data collection (YouTube Data API and Google Trends)

Run this script once from the repository folder:
    python3 collection/01_collect_data.py

Every result is saved to the data/ folder, so if the script stops partway
(quota limit, rate limit, lost connection), running it again picks up where
it left off instead of requesting everything again.
"""

import os
import re
import time
from itertools import product
from pathlib import Path

import pandas as pd
import requests
from pytrends.request import TrendReq

# ------------------------------------------------------------
# 0. Settings
# ------------------------------------------------------------

# The API key is read from a file called .env in the project folder that
# contains one line: YOUTUBE_API_KEY=your_key_here
env_file = Path(".env")
if env_file.exists():
    for line in env_file.read_text().splitlines():
        if "=" in line:
            name, value = line.split("=", 1)
            os.environ.setdefault(name.strip(), value.strip())

API_KEY = os.environ.get("YOUTUBE_API_KEY", "")
if not API_KEY:
    raise SystemExit("YOUTUBE_API_KEY is missing. Add it to the .env file.")

DATA = Path("data")
COMMENTS_DIR = DATA / "comments"
COMMENTS_DIR.mkdir(parents=True, exist_ok=True)

# Outlets and their YouTube handles. The script prints the channel it
# matches for each outlet so the matches can be checked.
OUTLETS = {
    "Al Jazeera English": "@aljazeeraenglish",
    "Arab News": "@arabnews",
    "BBC News": "@BBCNews",
    "DW News": "@dwnews",
    "CNBC International": "@CNBCInternational",
}

# Search terms used to find videos on each outlet's channel
SEARCH_TERMS = ["Vision 2030", "NEOM", "The Line Saudi", "Riyadh Season", "Saudi World Cup 2034"]

# Only videos uploaded on or after this date are collected
PUBLISHED_AFTER = "2021-01-01T00:00:00Z"

# A video is kept only if its title or description mentions one of these
RELEVANCE_PATTERN = r"saudi|neom|vision 2030|riyadh|the line|bin salman|\bmbs\b|world cup 2034"

# Each page holds up to 100 top-level comments, so 10 pages = up to 1,000
MAX_COMMENT_PAGES = 10

# Google Trends keywords (at most 5 per request)
TREND_TERMS = ["Vision 2030", "NEOM", "The Line Saudi", "Riyadh Season", "Saudi World Cup"]


# ------------------------------------------------------------
# 1. Helper for YouTube API requests
# ------------------------------------------------------------

class QuotaError(Exception):
    pass


def yt_get(endpoint, **params):
    """Send one request to the YouTube API and return the JSON body.

    Parameters set to None are left out, which is how the first page of
    comments skips the page token.
    """
    params = {k: v for k, v in params.items() if v is not None}
    params["key"] = API_KEY
    response = requests.get(
        f"https://www.googleapis.com/youtube/v3/{endpoint}",
        params=params,
        headers={"User-Agent": "University classroom project"},
        timeout=30,
    )
    body = response.json()

    if response.status_code != 200:
        try:
            reason = body["error"]["errors"][0]["reason"]
        except (KeyError, IndexError):
            reason = "unknown"
        # Quota errors stop the script; other errors are passed back
        if reason in ("quotaExceeded", "dailyLimitExceeded"):
            raise QuotaError("Daily YouTube API quota reached. Run the script again tomorrow; saved files are kept.")
        return {"error": reason}
    return body


# ------------------------------------------------------------
# 2. Find each outlet's channel ID
# ------------------------------------------------------------

channels_file = DATA / "channels.csv"

if not channels_file.exists():
    rows = []
    for outlet, handle in OUTLETS.items():
        # First try the channel handle, then fall back to a channel search
        body = yt_get("channels", part="snippet", forHandle=handle)
        if "error" not in body and body.get("items"):
            item = body["items"][0]
            channel_id, channel_title = item["id"], item["snippet"]["title"]
        else:
            body = yt_get("search", part="snippet", q=outlet, type="channel", maxResults=1)
            item = body["items"][0]
            channel_id, channel_title = item["snippet"]["channelId"], item["snippet"]["title"]
        rows.append({"outlet": outlet, "channel_id": channel_id, "channel_title": channel_title})
    pd.DataFrame(rows).to_csv(channels_file, index=False)

channels = pd.read_csv(channels_file)
print(channels, "\n")  # check that each outlet matched the right channel

# ------------------------------------------------------------
# 3. Search each channel for videos about Vision 2030
# ------------------------------------------------------------
# Each search costs 100 quota units (5 outlets x 5 terms = 2,500 units)

search_file = DATA / "video_search.csv"

if not search_file.exists():
    rows = []
    for (_, channel), term in product(channels.iterrows(), SEARCH_TERMS):
        body = yt_get(
            "search",
            part="snippet",
            channelId=channel["channel_id"],
            q=term,
            type="video",
            publishedAfter=PUBLISHED_AFTER,
            maxResults=50,
            order="relevance",
        )
        for item in body.get("items", []):
            rows.append({"video_id": item["id"]["videoId"], "outlet": channel["outlet"], "search_term": term})
    pd.DataFrame(rows, columns=["video_id", "outlet", "search_term"]).to_csv(search_file, index=False)

video_search = pd.read_csv(search_file)

# ------------------------------------------------------------
# 4. Collect video-level information
# ------------------------------------------------------------
# Up to 50 videos per request, 1 quota unit each

videos_file = DATA / "videos.csv"

if not videos_file.exists():
    video_ids = list(video_search["video_id"].unique())
    rows = []
    for start in range(0, len(video_ids), 50):
        batch = video_ids[start:start + 50]
        body = yt_get("videos", part="snippet,statistics", id=",".join(batch))
        for item in body.get("items", []):
            stats = item.get("statistics", {})
            rows.append({
                "video_id": item["id"],
                "title": item["snippet"]["title"],
                "description": item["snippet"].get("description", ""),
                "channel_id": item["snippet"]["channelId"],
                "video_published_at": item["snippet"]["publishedAt"],
                "view_count": stats.get("viewCount"),
                "video_like_count": stats.get("likeCount"),
                "comment_count": stats.get("commentCount"),
            })

    videos = pd.DataFrame(rows).merge(channels[["channel_id", "outlet"]], on="channel_id", how="left")

    # Keep only videos that are actually about Saudi Arabia or Vision 2030
    text = (videos["title"] + " " + videos["description"].fillna("")).str.lower()
    videos = videos[text.str.contains(RELEVANCE_PATTERN, regex=True)]
    videos.to_csv(videos_file, index=False)

videos = pd.read_csv(videos_file)
print("Relevant videos:", len(videos))

# ------------------------------------------------------------
# 5. Collect top-level comments for each video
# ------------------------------------------------------------
# 1 quota unit per page. Each video is saved to its own file, so a rerun
# skips videos that were already collected.


def get_comments(video_id, max_pages=MAX_COMMENT_PAGES):
    rows = []
    page_token = None

    for _ in range(max_pages):
        body = yt_get(
            "commentThreads",
            part="snippet",
            videoId=video_id,
            maxResults=100,
            order="time",
            textFormat="plainText",
            pageToken=page_token,
        )

        # Comments can be turned off for a video; skip it if so
        if "error" in body:
            break

        for item in body.get("items", []):
            comment = item["snippet"]["topLevelComment"]["snippet"]
            rows.append({
                "comment_id": item["snippet"]["topLevelComment"]["id"],
                "video_id": video_id,
                "text": comment["textDisplay"],
                "like_count": comment["likeCount"],
                "published_at": comment["publishedAt"],
                "reply_count": item["snippet"]["totalReplyCount"],
            })

        page_token = body.get("nextPageToken")
        if page_token is None:
            break

    return pd.DataFrame(rows, columns=["comment_id", "video_id", "text", "like_count", "published_at", "reply_count"])


to_collect = videos[videos["comment_count"].isna() | (videos["comment_count"] > 0)]

for video_id in to_collect["video_id"]:
    out_file = COMMENTS_DIR / f"{video_id}.csv"
    if out_file.exists():
        continue
    get_comments(video_id).to_csv(out_file, index=False)

comments = pd.concat([pd.read_csv(f) for f in COMMENTS_DIR.glob("*.csv")], ignore_index=True)
comments.to_csv(DATA / "comments.csv", index=False)
print("Comments collected:", len(comments))

# ------------------------------------------------------------
# 6. Google Trends
# ------------------------------------------------------------
# "today 5-y" returns weekly values. Google Trends often refuses requests
# (error 429), so the request is retried twice after a pause.

trends_time_file = DATA / "trends_over_time.csv"
trends_country_file = DATA / "trends_by_country.csv"

if not (trends_time_file.exists() and trends_country_file.exists()):
    over_time = by_country = None
    for attempt in range(1, 4):
        try:
            pytrends = TrendReq(hl="en-US", tz=0)
            pytrends.build_payload(TREND_TERMS, timeframe="today 5-y", geo="")
            over_time = pytrends.interest_over_time()
            by_country = pytrends.interest_by_region(resolution="COUNTRY", inc_low_vol=True)
            break
        except Exception as error:
            print(f"Google Trends attempt {attempt} failed: {error}")
            time.sleep(30 * attempt)

    if over_time is None or over_time.empty:
        # The analysis still runs without Google Trends; that section is skipped
        print("Google Trends did not respond, so the Trends section will be skipped. "
              "Run this script again later to add it.")
    else:
        # Save in long format: one row per date (or country) and keyword
        (over_time.drop(columns="isPartial", errors="ignore")
            .reset_index()
            .melt(id_vars="date", var_name="keyword", value_name="hits")
            .to_csv(trends_time_file, index=False))
        (by_country.reset_index()
            .rename(columns={"geoName": "location"})
            .melt(id_vars="location", var_name="keyword", value_name="hits")
            .to_csv(trends_country_file, index=False))

print("Data collection finished. Files are in the data/ folder.")
