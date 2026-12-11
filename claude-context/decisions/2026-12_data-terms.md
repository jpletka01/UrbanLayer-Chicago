# City data terms

## Item 179: the City of Chicago's required notice, site-wide (2026-12-11)

**Decision.** The City's Data Terms of Use require any application built on City data to show a fixed disclaimer "at the site where the … application can be accessed or downloaded". UrbanLayer showed none. It is now:
- printed in full in the landing page's footer;
- on a new page, `/data-terms`, with a link to the City's terms;
- linked from the side menu, so every app page reaches it (an icon when the menu is a strip; in the menu sheet on a phone).

The English wording is one constant (`frontend/src/app/dataTerms/disclaimerText.ts`), shown as is in both languages with `lang="en"`. Only the surrounding words are translated (Mexican Spanish, usted).

**Source of the wording.** The main terms page (`chicago.gov/city/en/narr/foia/data_disclaimer.html`) answered this build session with HTTP 403. The text was copied by script from the City's own copy of the same terms on its TIF map (`webapps1.chicago.gov/ChicagoTif/disclaimer.html`, read 2026-12-11), with whitespace collapsed. The coordinating session, which had read the main page the same day, then sent its wording: identical except that the main page writes "one’s" with a curly apostrophe, which we use. Only the disclaimer paragraph was compared, not the rest of the two pages.

**CPD's disclaimer: not shown.** The City's terms require following "any additional Terms of Use" of the department supplying the data, "including … requirements to include additional citations or disclaimers". The crimes dataset's description (`api/views/ijzp-q8t2.json`, read 2026-12-11) carries a CPD disclaimer of CPD's own liability, with limits on use (no deriving specific addresses, no unauthorized use of CPD's name or logo, "should not be used for comparison purposes over time"). It sets **no requirement to display** that text, so we don't.

**Alternatives.**
- Footer only: the app's pages have no footer.
- A section on `/privacy`: that page is English only and is about our handling of visitors' data.
- The full text on every page: adds a paragraph to screens held to word budgets (`page-design-rules`).

**Not covered.** The PDF report and the MCP connector's responses carry no copy of the notice; both are reached through the site. Other departments' dataset terms were not reviewed.

**Revisit if** the City changes the wording; counsel reads "site" as every page or every export; the crime patterns feature is approved (its PRD plans a CPD data note beside crime readings); or a dataset's terms ask for its own citation.

**Numbers**
- Before → after: pages showing or linking the notice, 0 → all pages with the side menu, plus the landing (2026-12-11).
- Reproduce: `grep -rn "modified for use from its original source" frontend/src`.
- Not measured: bundle size; clicks on the link (`page_view` records `data_terms`).
