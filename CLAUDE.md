# hoop2vec

## Writing

Everything a reader sees follows one style: the site's text, the model cards, share text, and the README. It's plain,
clear, and very concise. Write like a smart person explaining something to a friend, not a marketer or a textbook.
Readers are curious and a little nerdy, but they don't need any background in the topic.

Keep most sentences short and declarative, about 8 to 18 words, with one idea each. Split any sentence with more than
two commas, unless it's carrying a simple list. Use contractions and plain words. Give numbers context right away, and
spell out "percent" in prose. When a technical term comes up, explain it in plain language in the next sentence.
Use Oxford commas.

Cut any sentence that doesn't add information. Don't restate a point or end with a recap. Don't tell the reader how to
feel or announce that something is important, surprising, or honest. Prefer concrete details to adjectives.

Never use em dashes (use periods, commas, colons, semicolons, or parentheses), exclamation points, bold text, emojis,
rhetorical questions, "it's not X, it's Y," fake-suspense setups like "here's the thing," or groups of three just for
rhythm. Skip words like delve, journey, landscape, navigate, realm, crucial, robust, leverage, unlock, seamless,
testament, nuanced, profound, and vibrant. In longer prose, count points off in
sentences instead of bullet lists, and keep headers few and plain.

The README is bare bones: a one-line description, commands, and short lists. No paragraphs.

The site never names its data sources. It describes the type of data (play-by-play, box scores, aggregated season
stats). The one exception is the men's Ratings Compared page, which names the other rating sites it compares. It can say, briefly, that it's free, has no ads, and is open source. The README can name the specific sources.

`tests/test_style.py` checks the mechanical rules: no em dashes, banned words, exclamation points, or source names in
site text.

## Data downloads

Before any backfill or other large pull (more than a few hundred files), run `scripts/s3_data.sh pull LEAGUE [PATH]`
so the fetch code only asks the source for files we don't already have. Afterward, run `scripts/s3_data.sh push LEAGUE
[PATH]`. `design/s3_data.md` explains the layout and rules.
