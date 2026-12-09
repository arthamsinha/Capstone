# RegIntel Finance: presentation script (demo-led, about 17 minutes)

Deck: `docs/paper/RegIntel_Finance_Endterm_PPT.pptx` (25 slides). Speakers: Parth (M1), Yash (M2), Shreya (M3), Artham (M4 and platform). Guide: Dr. Sarika Bobde.

**Reading speed:** about 130 words a minute. Each module block below is 3 to 4 minutes spoken. Lines in *[brackets]* are actions, not words.

| Part | Speaker | Slides | Time |
|---|---|---|---|
| Introduction | all four | 1-3 | 2 min |
| Module 1: Filing Intelligence | Parth | 8, 10 (half) | 3.5 min |
| Module 2: Market Intelligence | Yash | 9, 12, 13 | 3.5 min |
| Module 3: Learning Tutor | Shreya | 11 (frontend), 13 | 3.5 min |
| Module 4: Virtual Portfolio and platform | Artham | 10 (line), 14-17 | 4 min |
| Closing | Shreya, Parth | 19-23, 25 | 1 min |

## Before you start (checklist, 5 minutes)
1. API and frontend running (`http://localhost:5173`). LLM keys stay **blank**: every AI text you will see is the deterministic fallback, and that is a feature you can point out.
2. Signed in as the demo user; admin account ready in a second window for the Review page.
3. Open tabs in this order: Company Intelligence (HDFC Bank), Market Overview, Compare (two banks), Financial Terms, Virtual Portfolio with a few orders already placed.
4. If anything fails, say "this is our fallback path" and continue from the screenshots in `docs/screenshots`. Never improvise a number.

---

## Introduction (slides 1 to 3, about 2 minutes)

**Parth** *[slide 1]*: Good morning, respected Ma'am and panel. We are Team RegIntel Finance, and our project is a regulatory-intelligence platform for Indian equities, built under the guidance of Dr. Sarika Bobde. I am Parth Pandya.

**Yash:** I am Yash Parkhi.

**Shreya:** I am Shreya Pawar.

**Artham:** And I am Artham Sinha.

**Parth** *[slide 2]*: Our talk follows four modules and a live demo. Module 1 turns filings into verified facts. Module 2 shows markets and company comparisons. Module 3 teaches finance terms. Module 4 is a virtual portfolio where a learner practises with pretend money. We will demo each one as we explain it.

**Parth** *[slide 3]*: The problem is simple. A beginner who wants to understand a company must read hundreds of pages of annual reports and offer documents. The facts are buried there. Chatbots can answer in seconds, but they usually cannot show where a number came from, and a wrong number looks as confident as a right one.

Our answer rests on one rule. **Every number the user sees must be traceable to a page, or be clearly labelled as calculated or illustrative.** And an AI model is never allowed to decide a fact. It may only reword facts that our own code has already checked. Keep that rule in mind; every module follows it.

*[Hand over to Parth for Module 1: he stays at the keyboard.]*

---

## Module 1: Filing Intelligence (Parth, slides 8 and 10, about 3.5 minutes)

*[Open Company Intelligence, sector Banking, HDFC Bank.]*

**Parth:** This is Company Intelligence. We hold 33 companies across 12 sectors. Here is HDFC Bank, with its CIN and ISIN. These are legal identity numbers issued by the Registrar of Companies and the depository. They tell us exactly which company this is, so we never confuse HDFC Bank with HDFC Life, and our entity resolver matches on them first.

On the right are **16 accepted regulatory facts**. Each one is a sentence like "B S R and Co LLP audits HDFC Bank". *[Click Inspect Evidence on that fact.]* Here is the proof: the document version, the page, the exact quote, and the page image. Nothing is accepted without this.

*[Switch to slide 8, the pipeline.]*

How does a fact get here? A filing PDF is hashed, so the same file is never stored twice. It is parsed page by page, with OCR as a fallback for scanned pages, split into chunks of about 400 tokens, and indexed with embeddings and keyword search.

Then a language model reads one chunk at a time and proposes relations, but only from a **closed list of six**: owns, promoter of, subsidiary of, supplies to, audits, lends to. Anything unclear must be left out. We then drop any proposal whose quote is not an exact substring of the chunk. The model cannot make up evidence.

*[Slide 10, Parth's half.]*

Next is entity resolution. We match by CIN or ISIN first, then by approved alias. A fuzzy name match is only ever a suggestion for a human, never an automatic merge. Then **six deterministic checks** run: the entities appear in the passage, the relation cue is present and not negated, the entity types fit, numbers are consistent, the period is consistent, and there is no conflict with an earlier version. Only facts that pass become accepted. Doubtful ones go to a review queue.

*[Show the graph.]* Accepted facts flow through a transactional outbox into the knowledge graph you see here. Standard view shows ownership and key people; Expert view adds auditors and lenders.

*[Switch to the admin window, Review page, make one decision.]* This is the human review step. A reviewer accepts or rejects, and the decision is logged.

One more honest point. Company **figures**, such as revenue and profit, do not come from the model at all. They come from a page-verified importer, 379 facts, and in total we hold 506 accepted facts.

And two honest limits. The accuracy evaluation of the model extraction, against a 48-relation gold set, is prepared but still **pending**; we are not quoting a score. And our one-call pipeline runs stage by stage, not yet as a single end-to-end job. I will hand over to Yash, who shows how this data is used.

---

## Module 2: Market Intelligence (Yash, slides 9, 12, 13, about 3.5 minutes)

*[Open Market Overview.]*

**Yash:** Module 2 shows markets and companies without giving advice. This is Market Overview. These index cards come from stored end-of-day prices: 86,485 daily bars in total. The bar here tells you the truth about freshness: whether the market is open, which date the prices are as of, and the data feeds. Angel One is our primary price source, Yahoo Finance is an unofficial fallback, and SEBI filings are the audited company data. If prices are behind, this amber banner says so instead of hiding it.

*[Click Sector Performance and the movers.]* Sector performance is a median return, so one extreme stock cannot distort the sector. The gainers and decliners exclude the least liquid 20 percent, so illiquid stocks do not dominate the list.

*[Open Compare, two banks, Beginner view.]*

Now the heart of this module. Compare puts companies side by side. In **Beginner view** you see 15 plain measures, such as company size, one-year return, P/E and debt. In **Expert view** you see 31, with formulas and notes. *[Switch to Expert.]*

Every number carries a provenance label. A number straight from a filing says so, with a link to the page. A number we calculated, like net profit margin, which is profit divided by revenue, shows the inputs. A number that mixes sources shows the weakest label. And if we do not have a verified source, the cell says "not available" with a reason. We never fill a gap with a guess. We also mark some measures not applicable for banks, because a bank's deposits are not industrial debt.

We show a per-row Highest or Lowest marker where there is a clear difference, but we never give an overall score or a "best stock" verdict.

*[Slide 9, guarded generation. Open the summary panel.]*

This summary is our guarded-generation pattern. Our code builds a pack of facts with ids. A model, Groq first and Gemini as backup, may only reword that pack, and it must cite those ids. A validator then checks every number and bans advice words. If the model fails, a template writes the text. For this demo the model keys are off on purpose, so what you see is the template path, and that is our safety net working.

*[Slide 12, then 13.]* Company Intelligence covers the 33 companies, and Home gives the overview. An opt-in scheduler can refresh prices after 16:45 India time, and a refresh is safe to repeat.

Limits: prices are end-of-day only, some companies show partial shareholding, and we have tested the model failover with mocks, not measured live model speed. Over to Shreya.

---

## Module 3: Learning Tutor (Shreya, slides 11 and 13, about 3.5 minutes)

*[Open Financial Terms, Browse tab.]*

**Shreya:** Module 3 is for the beginner who sees "P/E" or "promoter pledge" and does not know what it means. We have a glossary of **78 approved terms**, each with a plain meaning, why it matters, how to read it, an analogy, common misconceptions and its limits. Every term has a cited source, such as the Companies Act, SEBI regulations, accounting standards or NSE and BSE education material.

I want to be precise about where these come from. These are standard Indian regulatory vocabulary, curated for the screens in this platform. The wording is ours, written for beginners; the sources are the pointers to where each concept is formally defined. We did not take them from a research paper.

*[Open a term, for example P/E ratio, and click an example.]*

Here is the worked example. It shows the formula, the inputs and the result. These numbers are read from real company facts, using exact decimal arithmetic. They are not written by a model. When no real data fits, the example is clearly labelled illustrative.

*[Switch to Chat tab. Ask: "What is ROE?"]*

Now the tutor chat. Watch what happens to a question. First, personal data such as an email or PAN is masked. Then the question is sorted into one of ten intents. *[Ask: "Should I buy HDFC Bank?"]* This is an advice request, and the tutor answers with a fixed redirect and **does not call a model at all**. The same goes for price predictions. That is our hard line: we teach, we do not advise.

For legitimate questions, the system finds the term, builds the example, and may let a model reword it. Then a validator checks the numbers and banned phrases, and if anything fails we use the template. Answers are saved in the user's own private session, and users can delete them.

*[Ask something not in the glossary, for example "what is a stochastic oscillator?"]* When a question is not in the glossary, it goes to an unknown-term queue. *[Show Admin, Unknown terms, if time allows.]* An admin drafts and approves new terms. So the glossary grows only through human approval, and it deliberately stays on fundamentals and regulation, not chart trading.

*[Slide 11, frontend row.]* On the technology side, the interface is React with TypeScript, Tailwind for styling, ECharts for charts and Cytoscape.js for the graph.

Honest limits: we have not measured how faithful model-reworded answers are, and live model speed is unmeasured. We also know the glossary does not yet cover nine compare measures, mostly bank ratios, and we list those as next additions. Over to Artham for Module 4.

---

## Module 4: Virtual Portfolio and platform (Artham, slides 10 line, 14 to 17, about 4 minutes)

*[Open Virtual Portfolio.]*

**Artham:** Module 4 is a practice portfolio with virtual money: no broker, no real orders, no advice. Everything on this page comes from one source: a **ledger**. Each trade writes balanced entries that can never be edited or deleted. That is enforced in code and by database triggers. So any number here can be recomputed and audited.

*[Click Buy, enter a quantity, stay on preview.]* First, a preview. It shows the fee and the cash left, before anything is saved. Buys are free in our simulator; the fee, 0.1 percent plus Rs 20, is charged on sells only. Cash can never go negative, and the engine locks rows so two orders cannot spend the same cash. *[Place the order.]*

*[Open Analytics.]* Equity is cash plus holdings. Return is the change from starting cash. Volatility measures how bumpy the ride was. **Max drawdown** is the biggest fall from a peak, which shows the pain a learner would have felt. Allocation weights are rounded so they add to exactly 100 percent.

*[Behaviour and Attribution tabs.]* Behaviour describes how the learner traded: concentration, cash held, turnover, fees and holding periods, all descriptive and not a skill score. Attribution splits the gap to the Nifty into market effect, cash, fees, and the learner's own stock choices and timing, and compares against doing nothing.

*[Decisions tab, then Debrief.]* At order time the learner records why they traded. The debrief then narrates the session. It follows the same guarded pattern as Module 2: facts from the ledger, a model only if allowed, **six validator checks**, and a template fallback.

*[Slide 14 and 15, testing.]* On quality: of 655 loadable backend tests, 652 pass; I will not hide the other three. The API has 112 operations. Data is private to each user: 23 of 23 cross-user attempts were blocked.

*[Slide 17, security.]* Passwords use bcrypt, access tokens last 15 minutes, refresh tokens rotate and are stored hashed, and emailed one-time codes are used for verification. Every request carries an ID in structured logs, and the admin console has safety rules: nobody can demote or delete themselves, and the last admin is protected.

*[Slide 16, deployment.]* Honestly, the system runs locally today. Hosting is planned, and the Celery background worker needs Redis, which we have not run locally.

---

## Closing (slides 19 to 23 and 25, about 1 minute)

**Shreya** *[slides 19, 22]*: We worked as two pairs, Parth with Yash on filings and market, and Artham with me on learning, portfolio and platform, coordinating through contracts and tests.

**Parth** *[slide 23]*: Next, we will run the extraction accuracy evaluation on the gold set and publish the result as it comes, and host the system.

**Artham** *[slide 20, 21]*: Each of us has described our contribution on the next slides.

**Shreya** *[slide 25]*: The idea behind all four modules is the same: show where every number came from, label what is calculated, and never let a model decide a fact. Thank you, Ma'am and panel. We are happy to take questions.

---

## If asked (one-line safe answers)
- **"Is the extraction accurate?"** The evaluation is prepared and pending. We use checks and human review, and we are not quoting a score.
- **"Do you give advice?"** No. Advice and prediction questions get a fixed redirect and no model call.
- **"Why 78 terms?"** Scoped to what a beginner needs to read this platform, each cited and human-approved; the gaps are listed and the queue adds new terms.
- **"Is the AI the one deciding?"** No. It only rewords checked facts; a validator decides and a template is the fallback.
- **"Does it run live?"** It runs locally today; hosting is planned.
- More answers: `docs/EXAMINER_QA_Whole_Project.md` and `docs/RegIntel_Query_Log.pdf`.
