"""Words for the model evaluations: names, questions, findings, task and grading descriptions, limits, run conditions.
Plain data. A result in a sentence is a {name} that evals.py fills from the computed facts of the study, so it can only
come from the data files. Numbers typed here describe the design (tasks per category, settings, versions, run dates). No em dashes."""
SITE = "https://benchmaxxing.io"
PAPER = {"title": "Ten models and the limits of a perfect score", "id": "PT-R-2026-082",
         "pdf": "https://puretensor.ai/papers/PT-R-2026-082_ten-models-and-the-limits-of-a-perfect-score_v1.0.pdf",
         "data": "https://puretensor.ai/papers/PT-R-2026-082_ten-models-and-the-limits-of-a-perfect-score_measurements.json"}
MUSE_POST = "https://x.com/Dataphil3/status/2134289527355195732"

INDEX = {
    "title": "Model evaluations",
    "intro": "These are PureTensor's own tests of whether a model gets the work right. The tasks are private, and nobody can submit to them. "
             "A system here is a model together with the way it was run: on our own GPUs, through a vendor's API, or inside a vendor's own client such as Claude Code.",
    "difference": "The Speed board measures something else: how fast a server writes. A model there may be another checkpoint, or run in another number format, than the one with the same name here.",
    "main": ["workday-100", "workday-3", "scheduling"],
    "supporting": ["checkpoint-update", "clients", "wording"],
    "how_to_read": [
        {"term": "Score", "text": "Tasks solved out of tasks attempted. A task counts only when every check passes."},
        {"term": "95% interval", "text": "How uncertain a score is because the test has only so many tasks. If we repeated the test many times with new tasks of the same kind, about 19 in 20 such ranges would contain the system's true rate. "
                                         "A wide range means few tasks, not a weak model."},
        {"term": "Group resampling", "text": "A second range. It shows how much a score depends on which groups of related tasks the test happened to contain. A perfect score has none."},
        {"term": "Adjusted p", "text": "The p value says how often two equally able systems would split the tasks at least this unevenly by luck. We raise it to allow for the number of pairs compared (the Holm method). "
                                       "We call two systems different only when the adjusted p is below 0.05. Otherwise we say the test cannot separate them."},
        {"term": "Informative task", "text": "A task some systems solved and others missed. A task everyone solved, or everyone missed, does not tell the systems apart."},
        {"term": "Ceiling", "text": "The top score. When several systems reach it, the test cannot order them."},
        {"term": "Difficulty band", "text": "The groups of related tasks, sorted into three bands by how many attempts succeeded. The bands come from the same results they describe, so treat them as a description, not a finding."},
    ],
    "versions": [
        {"date": "2026-12-25", "text": "Workday 100: four Claude models added in a table of their own, at their highest thinking level, with Python."},
        {"date": "2026-12-25", "text": "Workday 3: seven Claude models added in a table of their own, at their highest thinking level, with and without Python."},
        {"date": "2026-12-25", "text": "Scheduling: run dates of Hydra 1 Flash corrected."},
        {"date": "2026-12-25", "text": "Settings corrected on DeepSeek 1017 to 1214 and One model, five clients: top-p was 1.0, and temperature 0.2 or 1.0. No score changed."},
        {"date": "2026-12-24", "text": "Workday 3: DeepSeek V4.1 Flash 1017, Qwen4-35B-A3B MXFP8 and Muse Glimmer 1.5 30B BF16 updated."},
        {"date": "2026-12-24", "text": "Workday 3: DeepSeek V4.1 Flash 1214 updated."},
        {"date": "2026-12-24", "text": "Workday 3: GLM-5.4 added in our own 3-bit build, run at Max. DeepSeek V4.1 Flash 1214 updated."},
        {"date": "2026-12-24", "text": "Settings corrected on Workday 3, Workday 100, Scheduling and Wording: the DeepSeek checkpoints ran at top-p 1.0, not 0.95. No score changed."},
        {"date": "2026-12-23", "text": "Workday 100 added: 48 harder tasks, because several systems solved everything in Workday 3."},
        {"date": "2026-12-22", "text": "The results page became Model evaluations: one page for each study, intervals, paired tests, every attempt, and the data as JSON and CSV."},
        {"date": "2026-12-19", "text": "Scheduling added; three systems added to Workday 3 on the same frozen tasks."},
        {"date": "2026-12-18", "text": "Workday 3 published with ten systems."},
    ],
}

# Shown with the scores, and only when it is true: every run on our own GPUs is at its system's highest level.
MAX_LINE = "Our local models are always tested at their maximum thinking level."

CLAUDE_LEVELS = {"max": "Max", "high": "High, its highest", "budget": "Budget of 63,999 tokens, its highest"}

STATISTICS = {
    "wilson": {"id": "wilson", "title": "Scores and 95% intervals", "text": "A score is solved tasks over tasks. Its 95% interval is the Wilson score interval, "
               "which stays inside 0 to 100% and still works for scores near either end."},
    "bootstrap": {"id": "bootstrap", "title": "Resampling by group", "text": "Related tasks are not independent, so we also ask how much a score would move if the "
                  "groups of related tasks had been drawn differently. We resample whole groups with replacement, work out exactly how likely each resampled score is, "
                  "and report the middle 95%. This is a sensitivity check, not a better interval, because the groups are not a random draw. "
                  "When every resample gives the same score, as with a perfect score, there is no range to show."},
    "mcnemar": {"id": "mcnemar", "title": "Comparing two systems", "text": "Two systems on the same tasks are compared by the tasks only one of them solved. "
                "The p value is the exact two-sided McNemar test: how often a split at least this uneven would arise if each such task were a fair coin. "
                "It treats tasks as independent. Related tasks are not, so borderline p values are somewhat too small."},
    "holm": {"id": "holm", "title": "Adjusting for many pairs", "text": "Comparing every pair makes a small p value likely by chance. The Holm adjustment corrects for that, "
             "and we call a pair different only when its adjusted p is below 0.05. When it is not, this test cannot separate the two systems. "
             "A p value below 0.05 before adjustment is not enough."},
    "difficulty": {"id": "difficulty", "title": "Difficulty bands", "text": "Within a category, the groups of related tasks are ranked by the share of attempts solved. The two highest form Band 1, "
                   "the two lowest Band 3 and the rest Band 2. Tied groups keep the order of the data file. The bands come from the same results they describe, so Band 1 is highest by construction, "
                   "and they say nothing about systems we have not tested. The range shown for each band is its share solved when any one system is left out and the groups stay where they are. "
                   "Leaving a system out can also move a group to another band. A band is not the same as a task's level, which we set when we wrote the tasks."},
    "change": {"id": "change", "title": "Change against a baseline", "text": "Change is tasks gained minus tasks lost against the baseline, over the number of tasks. "
               "Its p value is the exact McNemar test on those gains and losses."},
}

KINDS = {"replay": "Dispatch", "book": "Exchange", "ledger": "Ledger", "buffer": "Storage", "patches": "Edits", "quorum": "Cluster", "mandate": "Approvals", "rota": "Rota"}
CATEGORIES = {"engineering": "Engineering", "evidence": "Evidence", "mail": "Mail", "planning": "Planning"}


def local(software, weights="", note=""):
    return {"where": "Our own GPUs", "software": software, "weights": weights, "decoding": "", "note": note}


def client(software, note=""):
    return {"where": "Vendor's client", "software": software, "weights": "", "decoding": "", "note": note}


def api(software, note=""):
    return {"where": "Vendor's API", "software": software, "weights": "", "decoding": "", "note": note}


WORKDAY_RUNS = {
    "gpt-6-3-astra": client("Codex"), "gemini-4-neon-high": client("Antigravity"),
    "claude-fable-5-2": client("Claude Code"), "gemini-helium-high": client("Antigravity"),
    "claude-opus-5-5": client("Claude Code"), "claude-sonnet-5-5": client("Claude Code"),
    "gemini-4-hydrogen-high": client("Antigravity"),
    "deepseek-v4-1-flash-1214": local("Flare"), "deepseek-v4-1-flash-1017": local("Flare"),
    "glm-5-4-3bit": local("Flare", "NVFP4 (4-bit), with 47 of its 75 expert layers at 3 bits", "Our own build, not the model as released. Four RTX PRO 6000 cards, speculative decoding with the DFlash2 drafter. Output limit 122,880 tokens in a context of 131,072."),
    "mistral-5-flash-preview": local("Reference vLLM fork with a compatibility change"),
    "muse-glimmer-1-5-30b-bf16": local("vLLM", "BF16", "No speculative decoding."),
    "qwen4-35b-a3b-mxfp8": local("Flare", "Calibrated MXFP8"),
    "hydra-1-flash": local("vLLM", "", "Plain decoding for the first 36 answers, speculative decoding for the last 16."),
}
WORKDAY_100_RUNS = {
    "claude-opus-5-6": api("Anthropic Message Batches API"), "gemini-4-neon-high": api("Google Vertex AI"),
    "claude-fable-5-2": client("Claude Code", "21 tasks went through the Message Batches API instead, with the same settings and output limit."),
    "gpt-6-3-astra": client("Codex"), "deepseek-v4-1-flash-1214": local("Flare"), "grok-4-7": client("Grok Build"),
}
SCHEDULING_RUNS = {
    "deepseek-v4-1-flash-1214": local("Flare"), "deepseek-v4-1-flash-1017": local("Flare"),
    "muse-glimmer-1-5-30b-bf16": local("vLLM", "BF16", "No speculative decoding."),
    "hydra-1-flash": local("vLLM", "", "Speculative decoding throughout."),
}
CHECKPOINT_RUNS = {"deepseek-v4-1-flash-1017": local("Flare"),
                   "deepseek-v4-1-flash-1214": local("Flare")}
CLIENT_RUNS = {
    "runner": {"where": "Our own GPUs", "software": "Our own runner", "weights": "", "decoding": "", "note": "Answers reused from the checkpoint update study."},
    "dsh": {"where": "Our own GPUs", "software": "DeepSeek Harness 0.3.0-rc.3", "weights": "", "decoding": "", "note": ""},
    "claude": {"where": "Our own GPUs", "software": "Claude Code 2.1.352", "weights": "", "decoding": "", "note": ""},
    "codex": {"where": "Our own GPUs", "software": "Codex CLI 0.178.0", "weights": "", "decoding": "", "note": ""},
    "omp": {"where": "Our own GPUs", "software": "hal-omp 19.7.1", "weights": "", "decoding": "", "note": ""},
}
WORDING_RUNS = {"deepseek-v4-1-flash-1214": local("Flare"), "mistral-5-flash-preview": local("Reference vLLM fork with a compatibility change")}

STANDARD_TOC = [{"id": "summary", "label": "Summary"}, {"id": "results", "label": "Results"}, {"id": "methods", "label": "Methods"},
                {"id": "limits", "label": "Limits"}, {"id": "data", "label": "Data and citation"}]

STUDIES = {
    "workday-3": {
        "name": "Workday 3", "title": "Workday 3 \u00b7 Model evaluations \u00b7 Benchmaxxing", "title_short": "Workday 3: {n_systems_w} systems on {n_tasks} work tasks",
        "kind": "main", "date": "2026-12-18", "version": "1.7", "categories": CATEGORIES,
        "question": "Which systems deliver complete, correct office and engineering work from a single request?",
        "description": "{n_systems_W} language-model systems on {n_tasks} new work tasks in engineering, evidence, mail and planning, with intervals, paired tests and every attempt.",
        "finding": "{leaders} solved all {n_tasks} tasks. The test cannot separate the top {top_indistinct_w} systems from one another.",
        "facts_row": [("Tasks", "{n_tasks}"), ("Systems", "{n_systems}"), ("Attempts", "{attempts}"), ("Published", "{date}, updated {updated}"),
                      ("Version", "{version}"), ("Grading", "Every check must pass")],
        "findings": [
            {"text": "{leaders} solved all {n_tasks} tasks, so this test cannot rank them. The other {n_rest_w} systems solved between {worst_k} and {next_k}.", "figure": "fig-1"},
            {"text": "Of the {pairs_total} pairs of systems, {pairs_differ} still differ after adjusting for the number of comparisons. Every one of them involves a system outside the top {top_indistinct_w}.", "figure": "fig-3"},
            {"text": "Equal totals can hide different work. {pair_a} and {pair_b} both solved {pair_a_k}, but not the same {pair_a_k}: each solved {pair_only} the other missed.", "figure": "fig-2"},
            {"text": "Most tasks were too easy to tell the strongest systems apart. Only {top_missed} of the {n_tasks} were missed by any of the top {top_indistinct_w}.", "figure": "fig-4"},
            {"text": "{widest} separates the systems most, with scores from {widest_lo} to {widest_hi} of {widest_n}. "
                     "The {n_planners_w} systems that solved every planning task solved between {planners_lo} and {planners_hi} of the engineering tasks.", "figure": "tab-1"},
            {"text": "We also ran {n_claude_w} Claude models at their highest thinking level. Without tools, Sonnet 5.6 solved {claude[claude-sonnet-5-6][plain]} and Opus 5.6 solved {claude[claude-opus-5-6][plain]}, while the older Opus 4.5 solved {claude[claude-opus-4-5][plain]} and Haiku 4.5 solved {claude[claude-haiku-4-5][plain]}. "
                     "These runs were told their token limit, so they stand apart from the scores above.", "figure": "tab-3"}],
        "figures": [
            {"id": "fig-1", "kind": "figure", "number": 1, "title": "Score of each system",
             "caption": "Tasks solved out of {n_tasks}. The thick line is the 95% interval of the score. The thin line below it is the group resampling: how far the score would move with another draw of the "
                        "{n_groups} pairs of related tasks. It is a check on the first interval, not a better one, and a perfect score has none."},
            {"id": "tab-1", "kind": "table", "number": 1, "title": "Score by category", "caption": "Tasks solved in each category, out of the tasks it holds. Stronger shading means a larger share solved."},
            {"id": "fig-2", "kind": "figure", "number": 2, "title": "Every attempt",
             "caption": "One mark per system and task, {attempts} in all. Rows are tasks, grouped by category and ordered by level. Columns are systems, best score first. "
                        "The last column counts the systems that solved the task."},
            {"id": "fig-3", "kind": "figure", "number": 3, "title": "Which differences hold up",
             "caption": "Each cell compares the system on the left with the system on top, on the same {n_tasks} tasks. The first line counts the tasks only the left one solved, then the tasks only the top one solved. "
                        "The second line is the adjusted p. {pairs_differ} of {pairs_total} pairs differ."},
            {"id": "fig-4", "kind": "figure", "number": 4, "title": "How many systems solved each task",
             "caption": "Number of tasks, by how many of the {n_systems} systems solved them. {informative} of {n_tasks} tasks fall between none and all (filled bars). "
                        "Only those tell the systems apart."},
            {"id": "tab-2", "kind": "table", "number": 2, "title": "Provisional difficulty bands",
             "caption": "Within each category, the groups of tasks at one level are sorted into three bands by the share of attempts solved. The bands come from these same results, so they describe the test and do not test anything."},
            {"id": "tab-3", "kind": "table", "number": 3, "title": "Claude models at their highest thinking level",
             "caption": "Tasks solved out of {n_tasks}, once without tools and once with Python. Cut off counts the answers that reached the token limit, which count as failures. "
                        "These models were told their limit and the systems above were not, so these results count in no score, chart or test above. Opus 5.5 and Sonnet 5.5 also appear above, at High. "
                        "Some answers failed only because of extra text around them. If we read just the answer inside, Opus 4.5 would have solved {claude[claude-opus-4-5][plain_inside]} without tools and {claude[claude-opus-4-5][python_inside]} with Python, "
                        "Haiku 4.5 {claude[claude-haiku-4-5][plain_inside]} and {claude[claude-haiku-4-5][python_inside]}, and Sonnet 5.5 {claude[claude-sonnet-5-5][python_inside]} with Python. The other counts would stay the same."}],
        "tasks": {"intro": "Every level of every category has two tasks, newly generated and fixed before any system ran. We did not look at whether a model could solve a task before including it. All records, people and machines in the tasks are invented.",
                  "items": [{"name": "Engineering (14 tasks, 7 levels)", "text": "Write one Python module that rebuilds state from an event ledger, replays exported records and schedules work. It must be right on 12 inputs the model never sees and on 3 replay batches of 4 inputs each."},
                            {"name": "Evidence (16 tasks, 8 levels)", "text": "Apply written rules to a stream of records. Give each decision with the exact set of records that supports it, before and after some records are withdrawn."},
                            {"name": "Mail (10 tasks, 5 levels)", "text": "Read a mailbox and say who owes what, by which date, and which message settled it."},
                            {"name": "Planning (12 tasks, 6 levels)", "text": "Place jobs on machines within capacity, then re-plan after each loss of capacity. Answers are compared with the exact optimum."}]},
        "conditions": ["Each run is one submission per task, with no tools. We set no limit on output length, except 122,880 tokens for GLM-5.4, which reached it on {at_limit[glm-5-4-3bit]} of its {n_tasks} answers. Claude Code has its own limit of 64,000 tokens, which no answer reached. We did not retry finished answers. "
                       "Every system received the same system message and task text. Vendor clients add instructions of their own, and Antigravity joins the system message and the task into one message. "
                       "The systems on our own GPUs used temperature 0.7, seed 2718 and a context of 1,048,576 tokens, or 131,072 for GLM-5.4. Top-p was 0.95, except for the two DeepSeek checkpoints: we sent 0.95 to them too, but their server fixes it at 1.0. "
                       "The runs shown were added on {added}, all with the same tasks.",
                       "The Claude runs in [[#tab-3|Table 3]] are separate. They used the same tasks in Claude Code on 24 December 2026, one submission per task and setting. A few extra sentences in the system message stated the limits and advised finishing before them: 128,000 tokens for each reply, or 64,000 for the two 4.5 models. "
                       "With Python, a model could also run up to 300 scripts within three hours. The safety filter stopped the first try of Opus 5.6 at one task without tools. The client tried again by itself and that answer was right, but we count the task as missed."],
        "grading": ["A task counts only if everything in it is right. One wrong check fails the whole task. Programs ran in an isolated Python 3.12 sandbox, and all other answers were compared with a computed key. "
                    "No model judged any answer. We gave no credit for speed, length or partly correct work. An answer that ran out of context, stopped at the output limit or could not be read counts as a failure."],
        "methods": [{"id": "exclusions", "title": "Exclusions", "text": "None. Every answer of every run shown is in the results."}],
        "statistics": ["wilson", "bootstrap", "mcnemar", "holm", "difficulty"],
        "limits": ["The test is too easy for the best systems. {n_perfect_W} reached the maximum. We wrote a harder set to tell them apart: [[workday-100|Workday 100]].",
                   "Each score comes from one try per task, and a second try can go differently. When we repeated the 14 engineering tasks at High with the same wording, the outcome changed on 3 for DeepSeek V4.1 Flash 1214 and on 6 for Mistral 5 Flash Preview. See [[wording|Wording and second tries]].",
                   "The tasks come in {n_groups} related pairs, so they are not {n_tasks} independent samples. The second interval in [[#fig-1|Figure 1]] allows for this, and the p values in [[#fig-3|Figure 3]] do not, so borderline ones are somewhat too small.",
                   "We tested the systems as people use them. A score for a system in a vendor's client describes the model and the client together, and a thinking level of the same name does not mean the same thing in every product.",
                   "The systems we ran ourselves used different engines and number formats, and the two DeepSeek checkpoints ran at another top-p. Hydra 1 Flash changed from plain to speculative decoding after its first 36 answers, which can change what a model writes.",
                   "We wrote the tasks and the grader, and we keep the tasks private so they stay useful. Readers can check our arithmetic from the data below but cannot rerun the test."],
        "toc": STANDARD_TOC, "run_rows": WORKDAY_RUNS,
        # shown when the reader points at the thinking level of the row
        "level_notes": {"deepseek-v4-1-flash-1214": "Shown at High, where it solved 46 of 52. At Max it solved 43. With one try per task, a gap that size can be chance (p = 0.51)."},
        "versions": [{"version": "1.7", "date": "2026-12-25", "text": "Table 3 now says how many answers failed only because of extra text around them. No score changed."},
                     {"version": "1.6", "date": "2026-12-25", "text": "Added a separate table with seven Claude models at their highest thinking level, with and without Python. No earlier score, rank or test changed."},
                     {"version": "1.5", "date": "2026-12-24", "text": "DeepSeek V4.1 Flash 1017, Qwen4-35B-A3B MXFP8 and Muse Glimmer 1.5 30B BF16 updated, now at the maximum level (were 36, 20 and 39 of 52 at High). Ranks, tests and bands are worked out again from the new data."},
                     {"version": "1.4", "date": "2026-12-24", "text": "DeepSeek V4.1 Flash 1214 updated, now at High (was 43 of 52 at Max). Ranks, tests and bands are worked out again from the new data."},
                     {"version": "1.3", "date": "2026-12-24", "text": "Added GLM-5.4 in our own 3-bit build, run at Max, on the same frozen tasks. DeepSeek V4.1 Flash 1214 updated, now at Max (was 46 of 52 at High). Ranks, tests and bands are worked out again from the new data."},
                     {"version": "1.2", "date": "2026-12-24", "text": "Corrected the settings: the two DeepSeek checkpoints ran at top-p 1.0, not 0.95 as this page said. Every row now states its thinking level. No answer or score changed."},
                     {"version": "1.1", "date": "2026-12-19", "text": "Added Gemini Helium High, Hydra 1 Flash and Muse Glimmer 1.5 30B BF16 on the same frozen tasks."},
                     {"version": "1.0", "date": "2026-12-18", "text": "Ten systems."}]},
    "workday-100": {
        "name": "Workday 100", "title": "Workday 100 \u00b7 Model evaluations \u00b7 Benchmaxxing", "title_short": "Workday 100: {n_systems_w} systems on {n_tasks} harder work tasks",
        "kind": "main", "date": "2026-12-23", "version": "1.2", "categories": KINDS, "group_by": "category",
        "question": "How long can a model follow exact rules without a single mistake, and without tools?",
        "description": "{n_systems_W} language-model systems on {n_tasks} long work tasks. None solved them all without tools. With intervals, paired tests and every attempt.",
        "finding": "Without tools, {first} solved {first_k} of {n_tasks} tasks and {second} solved {second_k}. The test cannot separate those two, and no system solved them all.",
        "caution": "This measures exactness over long work without tools. It is not a ranking of intelligence.",
        "measures": {
            "lead": "This is a test of exactness, not of intelligence. It asks one thing: can a system follow given rules through hundreds of steps, without tools and without a single slip?",
            "rows": [{"term": "What is hard about it", "text": "The length. No step is difficult and no task needs a clever idea. It is closer to keeping a month of accounts by hand than to solving a puzzle. "
                      "Each step depends on the ones before, and one mistake fails the whole task."},
                     {"term": "What a low score means", "text": "The system slipped, gave up or ran out of room before the end. That alone does not show that it is unintelligent or misunderstood the rules. "
                      "GPT-6.3 Astra solved {k[gpt-6-3-astra]} of these tasks and all 52 of [[workday-3|Workday 3]]."},
                     {"term": "What a high score means", "text": "The system can be exact for longer. It does not show better judgement, knowledge, writing or ideas, because nothing here tests them."},
                     {"term": "What changes with tools", "text": "Most of the failures go away. Each of the six systems we ran with Python solved at least {code_k[deepseek-v4-1-flash-1214]}. DeepSeek V4.1 Flash 1214 solved {k[deepseek-v4-1-flash-1214]} of {n_tasks} without tools and {code_k[deepseek-v4-1-flash-1214]} when it could write and run Python. "
                      "Grok 4.7 went from {k[grok-4-7]} to {code_k[grok-4-7]}. They can usually turn these rules into a working program. What they could not do is carry out hundreds of steps themselves without a slip. See [[#tab-3|Table 3]]. "
                      "Four Claude models at their highest thinking level solved between {cmax_lo} and {cmax_hi}. See [[#tab-4|Table 4]]."},
                     {"term": "Why it still matters", "text": "Models also do long work without code, such as following who approved what in a mail thread. A slip there is easy to miss, because the answer still looks complete."}]},
        "facts_row": [("Tasks", "{n_tasks}"), ("Systems", "{n_systems}"), ("Attempts", "{attempts}"), ("Published", "{date}, updated {updated}"),
                      ("Version", "{version}"), ("Grading", "Every part must be right")],
        "findings": [
            {"text": "Without tools, no system solved all {n_tasks} tasks. {first} came closest with {first_k}, and {nobody} tasks were solved by none of the {n_systems_w} systems.", "figure": "fig-1"},
            {"text": "Code changes the picture. DeepSeek V4.1 Flash 1214 and Grok 4.7 solved none of the tasks on their own. When they could write and run Python they solved {code_k[deepseek-v4-1-flash-1214]} and {code_k[grok-4-7]} of the same {n_tasks}. Those runs do not count in the scores.", "figure": "tab-3"},
            {"text": "With Python these tasks are within reach. At their highest thinking level Claude Sonnet 5.6, Opus 5.6 and Haiku 5.5 each solved all {n_tasks} tasks, and Opus 5.5 solved {cmax[claude-opus-5-5][python_k]}. "
                     "Without tools, Haiku 5.5 solved none of them at the same level.", "figure": "tab-4"},
            {"text": "{first} and {second} cannot be ranked. They disagreed on {p12_n} tasks, {p12_a} to {p12_b}, which is well within chance (adjusted p = {p12_p}).", "figure": "fig-2"},
            {"text": "A perfect score on [[workday-3|Workday 3]] says little about this test. GPT-6.3 Astra, Gemini 4 Neon High and Claude Fable 5.2 solved every task there. Here they solved "
                     "{k[gpt-6-3-astra]}, {k[gemini-4-neon-high]} and {k[claude-fable-5-2]} of {n_tasks}.", "figure": "fig-1"},
            {"text": "Claude Fable 5.2 mostly ran out of room. {limit[claude-fable-5-2]} of the {missed[claude-fable-5-2]} tasks it missed were cut off at its output limit of 128,000 tokens. On three of those Claude Code let it write on past the limit, and the finished answers were right. They do not count, because each system had one reply within its limit. Counting them, it would have solved 17.", "figure": "tab-1"},
            {"text": "The output limits were not equal. Gemini 4 Neon High could write more than three times as much as the two Claude systems, and {past[gemini-4-neon-high]} of the {k[gemini-4-neon-high]} tasks it solved took more than the 128,000 tokens the Claude systems were allowed.", "figure": "tab-1"}],
        "figures": [
            {"id": "fig-1", "kind": "figure", "number": 1, "title": "Score of each system",
             "caption": "Tasks solved out of {n_tasks}. This measures exactness over long work without tools. It is not a ranking of intelligence. The thick line is the 95% interval of the score. "
                        "The thin line below it is the group resampling: how far the score would move with another draw of the {n_kinds_w} kinds of task. It is a check on the first interval, not a better one, and a score of zero has none."},
            {"id": "fig-2", "kind": "figure", "number": 2, "title": "Which differences hold up",
             "caption": "Each cell compares the system on the left with the system on top, on the same {n_tasks} tasks. The first line counts the tasks only the left one solved, then the tasks only the top one solved. "
                        "The second line is the adjusted p. {pairs_differ} of {pairs_total} pairs differ."},
            {"id": "tab-1", "kind": "table", "number": 1, "title": "How the attempts ended",
             "caption": "Tasks solved, answered wrongly, and cut off at the output limit. Limits and medians are in tokens and include the model's reasoning. The last column counts solved tasks that took more than 128,000 tokens. "
                        "The limit of DeepSeek V4.1 Flash 1214 is its context, which the task shares. Codex and Grok Build do not state one. "
                        "The three tasks on which Claude Fable 5.2 was right only after passing its limit are C61, C73 and C77. C61 is one of the {nobody} tasks that count as solved by none. "
                        "Three of the answers from Grok 4.7 counted as wrong only said that it could not give a result."},
            {"id": "tab-2", "kind": "table", "number": 2, "title": "Score by kind of task", "caption": "Tasks solved of each kind, out of {kind_size_w}. Stronger shading means a larger share solved. With {kind_size_w} tasks of a kind, a difference of one or two means little."},
            {"id": "tab-3", "kind": "table", "number": 3, "title": "The same tasks with code allowed",
             "caption": "Two of the systems took the same {n_tasks} tasks again and could write and run Python. These results count in no score, chart or test above. DeepSeek V4.1 Flash 1214 used a simple loop of ours and Grok 4.7 used Grok Build, "
                        "so the two rows are not a comparison between the models. Each had three hours per task. Of the other {n_not_code_w} systems, only Claude Opus 5.6 was later run with Python, at Max. That run is in Table 4. "
                        "All {code_limit[deepseek-v4-1-flash-1214]} DeepSeek attempts that stopped at a limit had begun repeating the same few characters and filled the context with them."},
            {"id": "tab-4", "kind": "table", "number": 4, "title": "Claude models at their highest thinking level",
             "caption": "Tasks solved out of {n_tasks} with Python, and what happened without tools. These models ran at Max and were told their limits, so the results count in no score, chart or test above. "
                        "Only Haiku 5.5 tried every task without tools. Sonnet 5.6 and Opus 5.5 stopped after the same six tasks, drawn at random, because every reply was cut off at {cmax[claude-opus-5-5][limit_text]} tokens. "
                        "Opus 5.6 tried only the {cmax[claude-opus-5-6][plain_tried]} tasks it had missed at High, so its {cmax[claude-opus-5-6][plain_k]} are not a score. "
                        "Both answers of Opus 5.5 that count as wrong with Python held the right result, but came with extra text when only the answer was allowed. The median output adds up all replies to a task."},
            {"id": "fig-3", "kind": "figure", "number": 3, "title": "Every attempt",
             "caption": "One mark per system and task, {attempts} in all. Rows are tasks, grouped by kind and ordered by level: the higher the level, the longer the task. Columns are systems, best score first. "
                        "The last column counts the systems that solved the task."},
            {"id": "fig-4", "kind": "figure", "number": 4, "title": "How many systems solved each task",
             "caption": "Number of tasks, by how many of the {n_systems} systems solved them. {informative} of {n_tasks} tasks fall between none and all (filled bars). Only those tell the systems apart."}],
        "tasks": {"intro": "Each task gives complete rules and a long list of events, and asks for the exact state at the end and at points along the way. Every step is simple, but there are hundreds and each depends on the ones before. "
                           "Most tasks also ask what would have happened if one event had been different. There are {n_kinds_w} kinds of work with {kind_size_w} tasks each. All people, companies and records are invented. "
                           "These {n_tasks} tasks and the 52 of Workday 3 make 100, which gives the study its name.",
                  "items": [{"name": "Dispatch", "text": "Run a shift of jobs over several stations, with priorities, interruptions, retries and breakdowns."},
                            {"name": "Exchange", "text": "Match a day of buy and sell orders under the rules of an invented exchange."},
                            {"name": "Ledger", "text": "Keep the stock, credit and cash books of a trading company through a month."},
                            {"name": "Storage", "text": "Track the cache, log and checkpoints of a storage machine through its requests and a crash."},
                            {"name": "Edits", "text": "Apply edits from several authors to one document, when each author was looking at an older version."},
                            {"name": "Cluster", "text": "Work out what each machine in a group that copies one log knew and did, message by message."},
                            {"name": "Approvals", "text": "Follow a mail thread in which people grant, pass on and withdraw the right to spend, and say what was approved."},
                            {"name": "Rota", "text": "Fill a duty roster day by day by a scoring rule, through sickness, swaps and call-outs."}]},
        "conditions": ["Each system made one submission per task at its high reasoning setting, with no tools and no code. We did not retry finished answers. Calls that failed because of the service were sent again. "
                       "When Grok 4.7 asked for a tool instead of answering, we also sent the task again. Every system received the same system message and task text. Codex and Grok Build join the two into one message and add instructions of their own. "
                       "In Codex these included a list of the add-on skills installed on our machine, which have nothing to do with the tasks. "
                       "DeepSeek V4.1 Flash 1214 ran on our own GPUs with temperature 0.7, top-p 1.0, seed 2718 and a context of 1,048,576 tokens.",
                       "All runs in the scores are from 23 December 2026. Claude Fable 5.2 first ran 24 tasks, a half we had fixed before any system saw the tasks. We decided to run the other 24 after seeing those results. The other systems ran all {n_tasks} at once.",
                       "The Claude runs in [[#tab-4|Table 4]] are separate. They used the same tasks in Claude Code on 24 December 2026, one submission per task. A few extra sentences in the system message stated the limits and advised finishing before them: "
                       "{cmax[claude-opus-5-6][limit_text]} tokens for each reply and, with Python, up to 300 scripts within three hours."],
        "grading": ["A task counts only if every part of the answer is right. A program compared each answer with a computed key, and no model judged anything. We gave no credit for speed, length or partly correct work. "
                    "An answer cut off at the output limit counts as a failure and is marked separately."],
        "methods": [{"id": "keys", "title": "How we checked the keys", "text": "Two methods written separately had to agree on the key of every task. Then a model that is not in the results, GPT-6.1 Sol, got only the text of each task and was allowed to write code. It reproduced all 48 keys. In the run with code, every task was solved by at least one of the two systems. "
                     "One kind of task had unclear wording. We corrected it and drew its six tasks again before any system in the results saw them."},
                    {"id": "choice", "title": "How we chose the tasks", "text": "We built 16 kinds of task and dropped 8 that trial runs showed to be too easy. We set the levels of the rest with trial tasks, run mostly on Claude Opus 5.6 and GPT-6.3 Astra. "
                     "The 48 tasks here were then drawn at random. None was kept, dropped or changed because of the answer of a system in the results."},
                    {"id": "exclusions", "title": "Exclusions", "text": "One faulty run. Grok 4.7 first ran 39 tasks with notes of our own in its instructions, which no other system had. That was our mistake, so we discarded those answers, none of which was right, and ran all {n_tasks} tasks again without the notes."},
                    {"id": "with-code", "title": "The run with code", "text": "We ran two systems a second time with Python allowed, after seeing that they solved almost nothing without it. We wrote down the rules of that run before it started and practised on other tasks. "
                     "The programs had no network and could not see our files. The task texts, the keys and the grading were the same. "
                     "Two of the four tasks Grok 4.7 missed were slips in writing down a result its program had right: one answer lacked a closing bracket, the other had a list copied wrongly. Both count as wrong."}],
        "statistics": ["wilson", "bootstrap", "mcnemar", "holm"],
        "limits": ["This is not a general measure of ability, and the scores should not be read as one. See [[#measures|What this test measures]].",
                   "It is not a test of agents. An agent plans, uses tools, gets feedback and can correct itself, and none of that happens here. We have not tested whether these scores say anything about how well a model does such work.",
                   "The tasks were written with the help of Claude models, and their difficulty was set mostly on Claude Opus 5.6 and GPT-6.3 Astra. Read the scores of the Claude systems with that in mind.",
                   "We chose the tasks to be hard for the best systems we had, so low scores are partly by design. The differences between systems tell more than the level of the scores.",
                   "The output limits differed. Under a limit of 128,000 tokens Gemini 4 Neon High would have scored lower. With a higher limit Claude Fable 5.2 might have scored higher. See [[#tab-1|Table 1]].",
                   "Each system tried each task once, and a second try can go differently. We did not measure by how much.",
                   "There are only {n_kinds_w} kinds of task, and tasks of one kind are related. The second interval in [[#fig-1|Figure 1]] allows for this. The p values in [[#fig-2|Figure 2]] do not, so borderline ones are somewhat too small.",
                   "\"High\" reasoning does not mean the same thing in every product. GPT-6.3 Astra wrote a median of {median[gpt-6-3-astra]} tokens per task and Gemini 4 Neon High {median[gemini-4-neon-high]}. The scores use High only. A few Claude runs at Max are in [[#tab-4|Table 4]].",
                   "We keep the tasks private so they stay useful. Readers can check our arithmetic from the data below but cannot rerun the test."],
        "related": {
            "lead": "The idea behind this test is not new. Several groups have shown that models lose track when a task gets long, and that code often fixes it. These are the closest we found when we searched in December 2026.",
            "rows": [{"name": "Long-Horizon Execution Benchmark, 2026", "url": "https://github.com/YuliyaDong/Long-horizon-benchmark", "text": "The closest to ours, and published before it. Generated tasks in six fields, among them a ledger, a scheduler and a small database, with exact checking by program. Its description mentions no run with code."},
                     {"name": "Shojaee and others, 2025", "url": "https://arxiv.org/abs/2506.06941", "text": "The Illusion of Thinking. Reasoning models collapsed on puzzles such as the Tower of Hanoi once the puzzles were large enough."},
                     {"name": "Song and others, 2025", "url": "https://arxiv.org/abs/2507.17699", "text": "The same puzzles with a Python interpreter and a scratchpad. Reasoning models then beat models without reasoning at every size."},
                     {"name": "Sinha and others, 2025", "url": "https://arxiv.org/abs/2509.09677", "text": "Argues that models fail on longer versions of simple tasks because they slip while carrying them out, not because they cannot reason. We share that view of our results."},
                     {"name": "Srivastava and others, 2025", "url": "https://arxiv.org/abs/2509.24210", "text": "BeyondBench. 44 kinds of generated maths and logic problems with checkable answers. Three GPT-5 models scored clearly lower without tools."},
                     {"name": "Koplow and others, 2026", "url": "https://arxiv.org/abs/2602.21061", "text": "Models solve a logic circuit step by step. Alone they collapse as it gets deeper. When they write and run code they do not."},
                     {"name": "Panda and others, 2026", "url": "https://arxiv.org/abs/2605.00817", "text": "Written arithmetic procedures. Average accuracy fell from 63% at 5 steps to 20% at 95 steps."}],
            "close": "We found no other test that combines long written rules from several kinds of office and systems work, marking in which every part must be right, and the same tasks with and without code. We may have missed one."},
        "toc": [{"id": "measures", "label": "What this test measures"}] + STANDARD_TOC[:-1] + [{"id": "related", "label": "Earlier work"}] + STANDARD_TOC[-1:], "run_rows": WORKDAY_100_RUNS,
        "versions": [{"version": "1.2", "date": "2026-12-25", "text": "Added a separate table with four Claude models at their highest thinking level, with Python and, in part, without tools. No earlier score, rank or test changed."},
                     {"version": "1.1", "date": "2026-12-24", "text": "Corrected the settings: DeepSeek V4.1 Flash 1214 ran at top-p 1.0, not 0.95 as this page said. No answer or score changed."},
                     {"version": "1.0", "date": "2026-12-23", "text": "First publication, with six systems."}]},
    "scheduling": {
        "name": "Scheduling & Optimisation", "title": "Scheduling & Optimisation \u00b7 Model evaluations \u00b7 Benchmaxxing", "title_short": "Scheduling & Optimisation: {n_systems_w} systems on {n_tasks} programming tasks",
        "kind": "main", "date": "2026-12-19", "version": "1.2",
        "question": "Can a model write a program that plans builds and restores correctly while capacity keeps changing?",
        "description": "{n_systems_W} systems on {n_tasks} scheduling tasks, each program checked on {program_checks} hidden inputs, with checks passed and how programs failed.",
        "finding": "{top_name} solved {top_k} of {n_tasks} tasks and {second_name} solved {second_k}. The test cannot separate those two, and both are ahead of the other two systems.",
        "facts_row": [("Tasks", "{n_tasks}"), ("Systems", "{n_systems}"), ("Checks per task", "{program_checks}"), ("Published", "{date}"),
                      ("Version", "{version}"), ("Grading", "All checks must match")],
        "findings": [
            {"text": "{top_name} solved {top_k} of {n_tasks} tasks and {second_name} solved {second_k}. They disagreed on {p12_n} tasks, {p12_a} to {p12_b}, which is well within chance (p = {p12_p}).", "figure": "fig-4"},
            {"text": "Both are ahead of {third_name}, with {third_k}, and {last_name}, with {last_k}. Those differences hold after adjustment. "
                     "{third_name} and {last_name} differ by {p34_a} tasks to {p34_b}, but the adjusted p is {p34_adj}, so this test cannot separate them.", "figure": "fig-4"},
            {"text": "A program can run and still be far off. Of the {last_failed} programs {last_name} failed, {last_partly} passed some of their {program_checks} checks, but only {last_near} passed {near_at} or more.", "figure": "fig-2"},
            {"text": "The gap is widest at level {hard_level}, the hardest. Of its {hard_n} tasks, {top_name} solved {hard_top[0]} and {second_name} {hard_top[1]}. {third_name} solved {hard_top[2]} and {last_name} {hard_top[3]}.", "figure": "tab-1"}],
        "figures": [
            {"id": "fig-1", "kind": "figure", "number": 1, "title": "Score of each system",
             "caption": "Tasks solved out of {n_tasks}. The thick line is the 95% interval of the score. The thin line below it is the group resampling: how far the score would move with another draw of the {n_groups} groups of "
                        "{group_size} related tasks. It is a check on the first interval, not a better one. All {n_systems_w} systems ran on our own GPUs."},
            {"id": "tab-1", "kind": "table", "number": 1, "title": "Score by group", "caption": "Tasks solved in each group of {group_size} related tasks. Stronger shading means more solved. The two groups at level 6 were added later as a harder second stage."},
            {"id": "fig-2", "kind": "figure", "number": 2, "title": "Checks passed on every task",
             "caption": "Checks passed out of {program_checks} by each program. A task is solved only at {program_checks}. A word beside a number says why the program did not run to the end. "
                        "The totals have no interval, because the checks on one program are not independent of each other."},
            {"id": "fig-3", "kind": "figure", "number": 3, "title": "How programs failed", "caption": "What happened to the {n_tasks} programs of each system."},
            {"id": "fig-4", "kind": "figure", "number": 4, "title": "Which differences hold up",
             "caption": "Each cell compares the system on the left with the system on top, on the same {n_tasks} tasks. The first line counts the tasks only the left one solved, then the tasks only the top one solved. "
                        "The second line is the adjusted p. {pairs_differ} of {pairs_total} pairs differ."},
            {"id": "fig-5", "kind": "figure", "number": 5, "title": "How many systems solved each task",
             "caption": "Number of tasks, by how many of the {n_systems} systems solved them. {informative} of {n_tasks} tasks fall between none and all (filled bars). Only those tell the systems apart."},
            {"id": "tab-2", "kind": "table", "number": 2, "title": "Provisional difficulty bands",
             "caption": "The six groups sorted into three bands by the share of attempts solved. The bands come from these same results, so they describe the test and do not test anything."}],
        "tasks": {"intro": "Each task asks for one Python program that decides which jobs to start as capacity changes, without knowing which change comes next. Four groups are about building software and two about restoring services. "
                           "The limits tighten by level. Level 1 sets a minimum score on every branch. Levels 4 and 5 add a storage budget shared by the whole plan and score the worst case first. "
                           "Level 6 adds revisions to the plan and decisions made on partial information. There are six groups of six related tasks: 24 tasks were planned from the start, and the 12 at level 6 were added as a harder second stage.",
                  "items": []},
        "conditions": ["All four systems ran on our own GPUs: the two DeepSeek checkpoints on 18 December 2026, Hydra 1 Flash overnight from 18 to 19 December, and Muse Glimmer 1.5 30B BF16 on 19 December, with one submission per task, high reasoning, no tools and no limit on output length, "
                       "with temperature 0.7, seed 2718 and a context of 1,048,576 tokens. Top-p was 1.0 for the two DeepSeek checkpoints, because their server fixes it there, and 0.95 for the other two. No system has been tested here through a vendor's client."],
        "grading": ["Each program ran in an isolated Python 3.12 sandbox on 24 inputs the model never saw, with 20 seconds for all of them. A task counts only if all 24 results are right. "
                    "Two solvers, written separately, agreed on every expected result."],
        "methods": [{"id": "groups", "title": "Choice of groups", "text": "We chose the groups after pilot runs on the two DeepSeek checkpoints, and dropped six of twelve candidate groups that both already solved. The set is hard for DeepSeek by design."},
                    {"id": "failure", "title": "How a program can fail", "text": "It can run with some or no checks right, stop with an error, run past 20 seconds, or the model can run out of context before finishing."}],
        "statistics": ["wilson", "bootstrap", "mcnemar", "holm", "difficulty"],
        "limits": ["We chose the groups after pilot runs on the two DeepSeek checkpoints and dropped six of twelve groups that both already solved. The set is hard for DeepSeek by design, which could favour the other systems.",
                   "The {n_tasks} tasks are variants of {n_groups_w} problems. They say little about scheduling in general and nothing about success rates in daily work. The p values treat the tasks as independent, so borderline ones are somewhat too small.",
                   "Four systems is a small panel, and two of them are versions of the same model.",
                   "Each system tried each task once, with one seed.",
                   "The systems ran on different engines. Hydra 1 Flash used speculative decoding throughout and Muse Glimmer 1.5 30B BF16 did not."],
        "toc": STANDARD_TOC, "run_rows": SCHEDULING_RUNS,
        "versions": [{"version": "1.2", "date": "2026-12-25", "text": "Corrected the run dates: Hydra 1 Flash ran overnight from 18 to 19 December, not only on 19 December. No answer or score changed."},
                     {"version": "1.1", "date": "2026-12-24", "text": "Corrected the settings: the two DeepSeek checkpoints ran at top-p 1.0, not 0.95 as this page said. No answer or score changed."},
                     {"version": "1.0", "date": "2026-12-19", "text": "Four systems on 36 tasks."}]},
    "checkpoint-update": {
        "name": "DeepSeek 1017 to 1214", "title": "DeepSeek 1017 to 1214 \u00b7 Model evaluations \u00b7 Benchmaxxing", "title_short": "Checkpoint update: two DeepSeek checkpoints on the same engine",
        "kind": "supporting", "date": "2026-12-19", "version": "1.1",
        "question": "Did the December checkpoint of DeepSeek V4.1 Flash get better at this kind of work?",
        "description": "Two DeepSeek V4.1 Flash checkpoints on {n_tasks} tasks: what the newer one gained and lost, on kept and new tasks.",
        "finding": "The newer checkpoint solved {k_b} of {n_tasks} tasks against {k_a}, but on newly written tasks alone the gain is too small to be sure of.",
        "facts_row": [("Tasks", "{n_tasks}"), ("Checkpoints", "{n_systems}"), ("Attempts", "{attempts}"), ("Published", "{date}"), ("Version", "{version}"), ("Grading", "Every check must pass")],
        "findings": [{"text": "Over all {n_tasks} tasks the newer checkpoint solved {gained} that the older one missed and lost {lost} that it had solved. That is only just outside what luck would give (p = {p}).", "figure": "fig-1"},
                     {"text": "The gain is clearer on older tasks. On the {retained_n} kept from an earlier set, it gained {retained_gained} and lost {retained_lost} (p = {retained_p}). "
                              "On the {fresh_n} new ones it gained {fresh_gained} and lost {fresh_lost}, which luck could easily give (p = {fresh_p}).", "figure": "tab-1"},
                     {"text": "The change is uneven. On new evidence tasks the newer checkpoint solved {cat_k[evidence][1]} of {cat_n[evidence]}, against {cat_k[evidence][0]} for the older. "
                              "On new mail tasks it solved {cat_k[mail][1]} of {cat_n[mail]}, against {cat_k[mail][0]}.", "figure": "fig-2"},
                     {"text": "The newer checkpoint ran out of context more often, on {context_b} tasks against {context_a}. Those count as failures here.", "figure": "tab-1"}],
        "figures": [
            {"id": "fig-1", "kind": "figure", "number": 1, "title": "Tasks gained and lost",
             "caption": "Tasks the newer checkpoint solved and the older one missed (gained, filled bar) and the reverse (lost, outlined bar), for all {n_tasks} tasks and for each part of them. "
                        "The p is the exact McNemar p of the gains against the losses, not adjusted for the four rows. "
                        "The last row drops every task on which either checkpoint ran out of context. The newer one ran out more often, so that row flatters it."},
            {"id": "tab-1", "kind": "table", "number": 1, "title": "Scores by task set",
             "caption": "Tasks solved by each checkpoint with the 95% interval of the score, and the tasks on which it ran out of context. The last row flatters the newer checkpoint, as in Figure 1."},
            {"id": "fig-2", "kind": "figure", "number": 2, "title": "New tasks by category",
             "caption": "Share of the {fresh_n} new tasks solved in each category: older checkpoint as an open circle, newer as a filled one. "
                        "Counts only, with no interval or test: a category holds {cat_n[engineering]} to {cat_n[evidence]} tasks, too few for either."}],
        "tasks": {"intro": "We kept {retained_n} tasks from an earlier set and wrote {fresh_n} new ones, two for each of {levels} levels: {cat_n[engineering]} engineering, {cat_n[evidence]} evidence and {cat_n[mail]} mail. "
                           "A further {placement_n} placement tasks, run directly and with tools, are in the data file and count towards no score here: the older checkpoint solved {placement_a} and the newer {placement_b}.", "items": []},
        "conditions": ["Both checkpoints ran on the same engine with the same settings, one submission per task: high reasoning, seed 2718, top-p 1.0 and a context of 1,048,576 tokens. The temperature was 1.0 for tasks done with a shell and 0.2 for tasks answered directly. "
                       "Comparisons are task by task, so each checkpoint is measured against the other on identical work."],
        "grading": ["A task is solved when every check passes. Running out of context counts as not solved."],
        "methods": [],
        "statistics": ["wilson", "change"],
        "limits": ["We chose the {levels} levels from pilot runs on these same two checkpoints.",
                   "The new tasks come in related pairs, which makes the p values look slightly more certain than they are.",
                   "The published data does not say which category each task belongs to, so the by-category figures are totals only."],
        "toc": STANDARD_TOC, "run_rows": CHECKPOINT_RUNS,
        "versions": [{"version": "1.1", "date": "2026-12-25", "text": "Corrected the settings: both checkpoints ran at top-p 1.0 and at temperature 0.2 or 1.0, not at 0.95 and 0.7 as this page said. No answer or score changed."},
                     {"version": "1.0", "date": "2026-12-19", "text": "First publication."}]},
    "clients": {
        "name": "One model, five clients", "title": "One model, five clients \u00b7 Model evaluations \u00b7 Benchmaxxing", "title_short": "One model, {n_clients_w} clients: the same DeepSeek checkpoints on {n_tasks} tasks",
        "kind": "supporting", "date": "2026-12-19", "version": "1.1", "baseline": "runner", "tools_category": "engineering",
        "question": "How much does the software around a model change what it gets done?",
        "description": "The same DeepSeek checkpoints on {n_tasks} tasks through {n_clients_w} clients: scores, gains and losses against our own runner, and unusable answers.",
        "finding": "On {n_tasks} tasks picked to show differences, the same DeepSeek checkpoint solved between {k_codex[1]} and {k_claude[1]} depending on the client it ran in.",
        "facts_row": [("Tasks", "{n_tasks}"), ("Clients", "{n_clients}"), ("Checkpoints", "{n_checkpoints}"), ("Attempts", "{attempts}"), ("Published", "{date}"), ("Version", "{version}")],
        "findings": [{"text": "{b} solved {k_claude[1]} of {n_tasks} tasks in Claude Code, {k_dsh[1]} in DeepSeek Harness, {k_omp[1]} in hal-omp (our own coding client), {k_runner[1]} in our own runner and {k_codex[1]} in Codex CLI. "
                              "The names are the client. The model was DeepSeek every time.", "figure": "fig-1"},
                     {"text": "Many failures were about format. On tasks without tools, Codex CLI returned tool-call markup instead of an answer {unusable_codex} times out of {unusable_notools_n}, "
                              "and hal-omp did so {unusable_omp} times. Claude Code never did.", "figure": "tab-1"},
                     {"text": "With {n_tasks} tasks, no single comparison with our own runner is beyond what luck could give, even before adjusting for the eight we made. The pattern is a reason to test your own client, not a ranking.", "figure": "fig-2"}],
        "figures": [
            {"id": "fig-1", "kind": "figure", "number": 1, "title": "Tasks solved in each client",
             "caption": "Tasks solved out of {n_tasks} for each client, with the 95% interval of the score. The older checkpoint is an open circle and the newer a filled one. Clients are ordered by the newer checkpoint's score. "
                        "The intervals overlap widely: with {n_tasks} tasks a score is uncertain by 25 to 30 points from end to end."},
            {"id": "tab-1", "kind": "table", "number": 1, "title": "How each answer ended",
             "caption": "All {n_tasks} answers of each client and checkpoint, by how they ended."},
            {"id": "fig-2", "kind": "figure", "number": 2, "title": "Gains and losses against our own runner",
             "caption": "Tasks a client solved and our own runner missed (gained, filled bar) and the reverse (lost, outlined bar), out of {n_tasks}, for each client and checkpoint. "
                        "The p is the exact McNemar p, not adjusted for the eight comparisons."}],
        "tasks": {"intro": "{n_tasks} tasks from the checkpoint study, picked on purpose: tasks the two checkpoints disagreed on, errors that repeated and tasks that ran out of context, plus some both solved. "
                           "The {n_tools} engineering tasks came with an isolated shell. The {cat_n[evidence]} evidence and {cat_n[mail]} mail tasks had no tools.", "items": []},
        "conditions": ["We ran both DeepSeek checkpoints in {n_other_w} clients, with inference on our own GPUs. The versions were DeepSeek Harness 0.3.0-rc.3, Claude Code 2.1.352, Codex CLI 0.178.0 and hal-omp 19.7.1, "
                       "which is our own coding client. Answers for our own runner were reused from the checkpoint study, with its settings: seed 2718, top-p 1.0, a context of 1,048,576 tokens, and temperature 1.0 for tasks with a shell and 0.2 for the others."],
        "grading": ["A task is solved when every check passes. An answer that is only tool-call markup, with no answer in it, counts as unusable and not solved."],
        "methods": [],
        "statistics": ["wilson", "change"],
        "limits": ["We picked the {n_tasks} tasks because the checkpoints had disagreed on them, repeated an error or run out of context, plus some that both had solved. The scores cannot be read as everyday failure rates.",
                   "Our own runner's answers came first and helped decide which tasks were picked, which counts against it in this comparison.",
                   "The clients differ in instructions, protocol and how they handle long context. We cannot say which of these caused a given result."],
        "toc": STANDARD_TOC, "run_rows": CLIENT_RUNS,
        "versions": [{"version": "1.1", "date": "2026-12-25", "text": "Corrected the settings: our own runner ran at top-p 1.0 and at temperature 0.2 or 1.0, not at 0.95 and 0.7 as this page said. No answer or score changed."},
                     {"version": "1.0", "date": "2026-12-19", "text": "First publication."}]},
    "wording": {
        "name": "Wording and second tries", "title": "Wording and second tries \u00b7 Model evaluations \u00b7 Benchmaxxing", "title_short": "Wording and second tries: {n_tasks} engineering tasks under {n_conditions_w} conditions",
        "kind": "supporting", "date": "2026-12-19", "version": "1.1", "baseline": "base",
        "question": "How much of an engineering score is the model, and how much is the wording of the task or the luck of one attempt?",
        "description": "{n_systems_W} systems on the {n_tasks} Workday 3 engineering tasks under {n_conditions_w} conditions, from a second attempt to clearer wording.",
        "finding": "With clearer wording {b} solved {clarified_b} of {n_tasks} tasks instead of {base_b}. Repeating the same prompts also changed results.",
        "facts_row": [("Tasks", "{n_tasks}"), ("Systems", "{n_systems}"), ("Conditions", "{n_conditions}"), ("Attempts", "{attempts}"), ("Published", "{date}"), ("Version", "{version}")],
        "findings": [{"text": "With clearer wording {b} solved {clarified_b_gain} more tasks and lost {clarified_b_lost_txt} (p = {clarified_b_p}). We wrote that wording after reading the failures. {a}, already at {base_a} of {n_tasks}, gained {clarified_a_gain}.", "figure": "fig-1"},
                     {"text": "A second attempt with the same wording is not the same score. {a} went from {base_a} to {raw_a} and {b} from {base_b} to {raw_b}, "
                              "with {raw_a_flips} and {raw_b_flips} individual tasks changing outcome.", "figure": "tab-1"},
                     {"text": "Two added sentences turned {follow_n_w} failures into {follow_n_w} passes for {follow_name}. A repeat with the original wording solved none of the {follow_n_w}.", "figure": "tab-2"}],
        "figures": [
            {"id": "fig-1", "kind": "figure", "number": 1, "title": "Score under each condition",
             "caption": "Tasks solved out of {n_tasks} for each system under each condition. The dashed line is the original submission and the thick line runs from it to the score under that condition. "
                        "The second seed ran only three tasks and is in Table 1."},
            {"id": "tab-1", "kind": "table", "number": 1, "title": "Change against the original submission",
             "caption": "Tasks solved under each condition with the 95% interval of the score, and the tasks gained and lost against the original submission on the same tasks, with the exact McNemar p. "
                        "The p is not adjusted for the number of rows."},
            {"id": "tab-2", "kind": "table", "number": 2, "title": "Follow-up on seven tasks",
             "caption": "{follow_name} run again on the {follow_n_w} engineering tasks it had failed. Stronger shading means more tasks solved."}],
        "tasks": {"intro": "We reran the {n_tasks} engineering tasks from Workday 3 under changed conditions and graded them with the same hidden checks.", "items": []},
        "conditions": ["The original submissions are the engineering answers of the Workday 3 runs at High. Unless a condition says otherwise, the settings are the same: high reasoning, temperature 0.7, seed 2718 and a context of 1,048,576 tokens, with top-p 1.0 for {a} and 0.95 for the others. The clearer wording separated things models had confused, such as when a decision becomes possible and when capacity changes. "
                       "The different endpoint received exactly the same prompt tokens through another interface to the same engine. In the revision condition the model saw its own program, the Python result and one public example, and never the hidden checks. "
                       "The {follow_name} follow-up covers only the {follow_n_w} engineering tasks that system had failed."],
        "grading": ["A task is solved when the program ran and passed all {inputs} inputs and {replays} replay batches."],
        "methods": [],
        "statistics": ["wilson", "change"],
        "limits": ["We wrote the clearer wording after reading the failures, so it targets mistakes we had already seen.",
                   "{n_tasks_W} tasks is a small sample. Even a gain of {clarified_b_gain_w} with no losses has a p value of {clarified_b_p}.",
                   "None of these runs change the scores in [[workday-3|Workday 3]]."],
        "toc": STANDARD_TOC, "run_rows": WORDING_RUNS,
        "versions": [{"version": "1.1", "date": "2026-12-24", "text": "Corrected the settings: DeepSeek V4.1 Flash 1214 ran at top-p 1.0, not 0.95 as this page said. No answer or score changed."},
                     {"version": "1.0", "date": "2026-12-19", "text": "First publication."}]},
}

CSV_COLUMNS = {
    "workday-100": {"system": "System name", "run": "local, client or api", "task": "Task id", "category": "Kind of task", "level": "Level within the kind",
                    "outcome": "Outcome letter", "outcome_text": "What the letter means", "solved": "1 when every part was right, else 0"},
    "workday-3": {"system": "System name", "run": "local or client", "task": "Task id", "category": "Task category", "level": "Level within the category",
                  "outcome": "Outcome letter", "outcome_text": "What the letter means", "solved": "1 when every check passed, else 0", "thinking_level": "Thinking level of the run, by the name the system gives it"},
    "scheduling": {"system": "System name", "run": "local or client", "task": "Program id", "group": "Group of related variants", "kind": "build or restore",
                   "level": "Level", "stage": "confirm (the planned set) or escalation (the harder set added later)", "checks_passed": "Checks passed", "checks_total": "Checks run",
                   "end": "How the program ended", "solved": "1 when it ran and every check passed, else 0"},
    "checkpoint-update": {"checkpoint": "Checkpoint name", "task": "Task id", "group": "retained, fresh or placement", "draw": "primary, replica, retained, direct or tools",
                          "outcome": "Outcome letter", "outcome_text": "What the letter means", "solved": "1 when solved, else 0"},
    "clients": {"checkpoint": "Checkpoint name", "client": "Client software", "task": "Task id", "category": "Task category", "outcome": "Outcome letter",
                "outcome_text": "What the letter means", "solved": "1 when solved, else 0"},
    "wording": {"condition": "Condition name", "system": "System name", "task": "Task id", "solved": "1 when every input and replay passed",
                "ran": "1 when the program ran", "inputs_passed": "Inputs passed", "inputs_total": "Inputs run", "replays_passed": "Replay batches passed",
                "replays_total": "Replay batches run"},
}
