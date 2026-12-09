# Online Discussion of Saudi Arabia's Vision 2030

SURV727 final project by Landon Townsend.

This project asks whether online discussion of Saudi Arabia's Vision 2030 became more skeptical after the April 2024 reports that NEOM and The Line had been scaled back. It uses YouTube comments on news coverage (collected with the YouTube Data API v3) and weekly Google Trends search interest, and analyzes them with an LDA topic model and sentiment analysis in R.

The report is `vision2030_report.pdf`, generated from `vision2030_report.qmd`.

## Repository contents

| Path | Contents |
|---|---|
| `vision2030_report.qmd` | Quarto file that reproduces every number, table and figure in the report |
| `vision2030_report.pdf` | Rendered report |
| `references.bib` | References |
| `data/videos.csv` | The 121 videos selected for the study (title, outlet, upload date, view count) |
| `data/comments.csv` | 21,949 top-level comments on those videos (text, date, likes); no usernames were collected |
| `data/trends_over_time.csv`, `data/trends_by_country.csv` | Weekly Google Trends search interest, November 2021 to November 2026 |
| `data/raw/` | Search results and candidate videos used to build the sample (the selection is reproduced in the Quarto file) |
| `data/*.rds` | Cached topic models and sentiment scores, so the report renders in a few minutes |
| `collection/` | Python scripts that collected the data from the YouTube Data API and Google Trends |

## Reproducing the report

1. Open `vision2030-youtube.Rproj` in RStudio, or set the working directory to this folder.
2. Install the R packages:

   ```r
   install.packages(c("tidyverse", "tidytext", "DBI", "RSQLite", "quanteda", "seededlda",
                      "sentimentr", "textclean", "lexicon", "knitr", "kableExtra"))
   ```

3. Render the report:

   click **Render** in RStudio, or run `quarto render vision2030_report.qmd` in the terminal. A LaTeX installation is needed for the PDF; `tinytex::install_tinytex()` provides one.

The cached files in `data/` are reused only if they match the cleaned data. To refit everything from scratch, delete `data/*.rds` and `data/lda_kselect.rds.docs` before rendering; comparing 33 topic models takes about 10 to 15 minutes. Results were produced with R 4.3.3, quanteda 4.5, seededlda 1.4 and sentimentr 2.9, and small differences may appear with other package versions.

## Re-collecting the data (optional)

The data were collected in December 2026 with the Python scripts in `collection/`, which need a YouTube Data API key in a file named `.env` (`YOUTUBE_API_KEY=your_key`):

```bash
pip install -r collection/requirements.txt
python3 collection/01_collect_data.py      # channel searches, videos, comments, Google Trends
python3 collection/02_refine_collection.py # YouTube-wide searches and the final video selection
```

The scripts write to `data/`; the search results and candidate video files were then moved to `data/raw/`. Because YouTube comments and search results change over time, a new collection will not match the archived data exactly, which is why the data used in the report are included here.
