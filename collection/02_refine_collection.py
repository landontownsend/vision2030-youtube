"""
SURV727 Final Project: Online Public Discussion of Vision 2030
Script 2: Expand and refine the collection

The first collection searched only five channels and kept any video that
mentioned Saudi Arabia, so most of it turned out to be general Middle East
news. This script:
  1. searches all of YouTube for Vision 2030 topics,
  2. keeps only videos from English-language news and media outlets whose
     titles are actually about Vision 2030 or its projects,
  3. collects up to 2,000 comments per video, and
  4. tries Google Trends again.

Run from the repository folder, after 01_collect_data.py:
    python3 collection/02_refine_collection.py
"""

import os
import re
import shutil
import time
from pathlib import Path

import pandas as pd
import requests
from pytrends.request import TrendReq

# ------------------------------------------------------------
# 0. Settings
# ------------------------------------------------------------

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

SEARCH_TERMS = [
    "Saudi Vision 2030", "NEOM", "The Line Saudi Arabia", "NEOM The Line",
    "Riyadh Season", "Saudi Arabia 2034 World Cup", "Saudi megaprojects", "Mukaab",
]
SEARCH_ORDERS = ["relevance", "viewCount"]
PUBLISHED_AFTER = "2021-01-01T00:00:00Z"
MAX_COMMENT_PAGES = 20  # up to 2,000 top-level comments per video

# News and media outlets that are kept, matched against the channel name,
# with the name used for each outlet in the analysis
OUTLET_PATTERNS = {
    r"al jazeera": "Al Jazeera",
    r"\bbbc\b": "BBC",
    r"^dw\b|\bdw news\b|\bdw documentary\b|\bdw business\b": "DW",
    r"cnbc": "CNBC",
    r"bloomberg": "Bloomberg",
    r"wall street journal|\bwsj\b": "Wall Street Journal",
    r"financial times": "Financial Times",
    r"the economist": "The Economist",
    r"^vox$": "Vox",
    r"sky news": "Sky News",
    r"channel 4 news": "Channel 4 News",
    r"abc news": "ABC News",
    r"\bcnn\b": "CNN",
    r"france 24": "France 24",
    r"\bwion\b": "WION",
    r"trt world": "TRT World",
    r"arab news": "Arab News",
    r"al arabiya": "Al Arabiya",
    r"^cna\b|cna insider": "CNA",
    r"business insider|^insider": "Business Insider",
    r"vice news|^vice$": "VICE",
    r"the guardian|guardian news": "The Guardian",
    r"reuters": "Reuters",
    r"nbc news": "NBC News",
    r"cbs news|60 minutes": "CBS News",
    r"\bpbs\b|frontline": "PBS",
    r"euronews": "Euronews",
    r"the telegraph": "The Telegraph",
    r"middle east eye": "Middle East Eye",
    r"the b1m": "The B1M",
    r"tldr news": "TLDR News",
    r"yahoo finance": "Yahoo Finance",
}


def outlet_name(channel_title):
    title = str(channel_title).lower().strip()
    for pattern, name in OUTLET_PATTERNS.items():
        if re.search(pattern, title):
            return name
    return None


RELEVANT_TITLE = re.compile(
    r"vision 2030|neom|riyadh season|world cup 2034|2034 world cup|mega.?project|giga.?project|mukaab|"
    r"qiddiya|diriyah|red sea global|red sea project|expo 2030|trojena|oxagon|sindalah|jeddah tower|"
    r"king salman park|riyadh metro"
)


def is_relevant(title):
    """A video is kept if its title is about Vision 2030 or one of its projects."""
    t = str(title).lower()
    if RELEVANT_TITLE.search(t):
        return True
    if "the line" in t and re.search(r"saudi|neom|city|desert|mbs", t):
        return True
    if "saudi" in t and re.search(r"world cup|tourism|futur|reform|diversif|mirror|skyscraper|megacit|entertainment", t):
        return True
    return False


# ------------------------------------------------------------
# 1. Helper for YouTube API requests
# ------------------------------------------------------------

def yt_get(endpoint, **params):
    params = {k: v for k, v in params.items() if v is not None}
    params["key"] = API_KEY
    response = requests.get(f"https://www.googleapis.com/youtube/v3/{endpoint}", params=params, timeout=30)
    body = response.json()
    if response.status_code != 200:
        try:
            reason = body["error"]["errors"][0]["reason"]
        except (KeyError, IndexError):
            reason = "unknown"
        if reason in ("quotaExceeded", "dailyLimitExceeded"):
            raise SystemExit("Daily YouTube API quota reached. Run this script again tomorrow; saved files are kept.")
        return {"error": reason}
    return body


# ------------------------------------------------------------
# 2. Search all of YouTube
# ------------------------------------------------------------
# 8 terms x 2 orderings = 16 searches, 100 quota units each

global_search_file = DATA / "video_search_global.csv"

if not global_search_file.exists():
    rows = []
    for term in SEARCH_TERMS:
        for order in SEARCH_ORDERS:
            body = yt_get("search", part="snippet", q=term, type="video", publishedAfter=PUBLISHED_AFTER,
                          maxResults=50, order=order, relevanceLanguage="en")
            for item in body.get("items", []):
                video_id = item.get("id", {}).get("videoId")
                if video_id:  # skip results that are channels or playlists
                    rows.append({"video_id": video_id, "search_term": term, "order": order})
    pd.DataFrame(rows, columns=["video_id", "search_term", "order"]).to_csv(global_search_file, index=False)

global_search = pd.read_csv(global_search_file)

# ------------------------------------------------------------
# 3. Video information for every candidate video
# ------------------------------------------------------------

broad_videos_file = DATA / "videos_broad.csv"
if not broad_videos_file.exists():
    shutil.copy(DATA / "videos.csv", broad_videos_file)  # keep the first collection
broad_videos = pd.read_csv(broad_videos_file)

global_videos_file = DATA / "videos_global.csv"
if not global_videos_file.exists():
    new_ids = [v for v in global_search["video_id"].unique() if v not in set(broad_videos["video_id"])]
    rows = []
    for start in range(0, len(new_ids), 50):
        body = yt_get("videos", part="snippet,statistics", id=",".join(new_ids[start:start + 50]))
        for item in body.get("items", []):
            stats = item.get("statistics", {})
            rows.append({
                "video_id": item["id"],
                "title": item["snippet"]["title"],
                "description": item["snippet"].get("description", ""),
                "channel_id": item["snippet"]["channelId"],
                "channel_title": item["snippet"]["channelTitle"],
                "video_published_at": item["snippet"]["publishedAt"],
                "view_count": stats.get("viewCount"),
                "video_like_count": stats.get("likeCount"),
                "comment_count": stats.get("commentCount"),
            })
    pd.DataFrame(rows).to_csv(global_videos_file, index=False)

global_videos = pd.read_csv(global_videos_file)

# ------------------------------------------------------------
# 4. Keep only relevant videos from news and media outlets
# ------------------------------------------------------------

channels = pd.read_csv(DATA / "channels.csv")
first = broad_videos.merge(channels[["channel_id", "channel_title"]], on="channel_id", how="left")
first = first.drop(columns="outlet")

combined = pd.concat([first, global_videos], ignore_index=True).drop_duplicates("video_id")
combined["outlet"] = combined["channel_title"].map(outlet_name)
combined = combined[combined["outlet"].notna() & combined["title"].map(is_relevant)]
combined = combined[combined["video_published_at"] >= PUBLISHED_AFTER]

print(f"Relevant videos from news and media outlets: {len(combined)}")
print(combined["outlet"].value_counts().to_string(), "\n")

# ------------------------------------------------------------
# 5. Comments (videos already collected are skipped, but videos that
#    may have more than 1,000 comments are topped up to 2,000)
# ------------------------------------------------------------

def get_comments(video_id, max_pages=MAX_COMMENT_PAGES):
    rows, page_token = [], None
    for _ in range(max_pages):
        body = yt_get("commentThreads", part="snippet", videoId=video_id, maxResults=100,
                      order="time", textFormat="plainText", pageToken=page_token)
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


to_collect = combined[combined["comment_count"].isna() | (combined["comment_count"] > 0)]
for _, video in to_collect.iterrows():
    out_file = COMMENTS_DIR / f"{video['video_id']}.csv"
    if out_file.exists():
        existing = pd.read_csv(out_file)
        if len(existing) < 1000:  # already complete
            continue
    get_comments(video["video_id"]).to_csv(out_file, index=False)

comment_files = [COMMENTS_DIR / f"{v}.csv" for v in combined["video_id"] if (COMMENTS_DIR / f"{v}.csv").exists()]
comments = pd.concat([pd.read_csv(f) for f in comment_files], ignore_index=True)

# The analysis notebook reads these two files
combined.drop(columns="channel_title").to_csv(DATA / "videos.csv", index=False)
comments.to_csv(DATA / "comments.csv", index=False)
print(f"Comments on relevant videos: {len(comments)}")

# The topic models must be refit on the new data
(DATA / "lda_models.joblib").unlink(missing_ok=True)

# ------------------------------------------------------------
# 6. Try Google Trends again
# ------------------------------------------------------------

TREND_TERMS = ["Vision 2030", "NEOM", "The Line Saudi", "Riyadh Season", "Saudi World Cup"]
trends_time_file = DATA / "trends_over_time.csv"
trends_country_file = DATA / "trends_by_country.csv"

if not trends_time_file.exists():
    for attempt in range(1, 4):
        try:
            pytrends = TrendReq(hl="en-US", tz=0)
            pytrends.build_payload(TREND_TERMS, timeframe="today 5-y", geo="")
            over_time = pytrends.interest_over_time()
            by_country = pytrends.interest_by_region(resolution="COUNTRY", inc_low_vol=True)
            (over_time.drop(columns="isPartial", errors="ignore").reset_index()
                .melt(id_vars="date", var_name="keyword", value_name="hits").to_csv(trends_time_file, index=False))
            (by_country.reset_index().rename(columns={"geoName": "location"})
                .melt(id_vars="location", var_name="keyword", value_name="hits").to_csv(trends_country_file, index=False))
            print("Google Trends collected.")
            break
        except Exception as error:
            print(f"Google Trends attempt {attempt} failed: {error}")
            time.sleep(30 * attempt)

print("DONE")
