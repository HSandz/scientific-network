/**
 * D044 and D046: the canvas follows each new question, off-topic replies show no evidence, follow-ups send a
 * minimal history, and a conversation stops at its token limit. Only POST /api/ask is replaced;
 * the rest runs against the real API (Bolt 7690), as in walk-canvas.spec.ts.
 */
import { expect, test, type Page, type Route } from "@playwright/test";

test.use({ viewport: { width: 1440, height: 900 } });

type Events = Array<[string, unknown]>;
type Sent = { question: string; history?: Array<{ question: string; results: string[] }>; tokens_used?: number; resolved_overrides?: Record<string, string> };

const sse = (events: Events) => events.map(([name, data]) => `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`).join("");

/** Answers each request with the next scripted stream and keeps what was sent. */
async function script(page: Page, ...streams: Events[]) {
  const sent: Sent[] = [];
  await page.route("**/api/ask", async (route: Route) => {
    sent.push(route.request().postDataJSON());
    await route.fulfill({ status: 200, contentType: "text/event-stream", body: sse(streams[Math.min(sent.length, streams.length) - 1]) });
  });
  return sent;
}

const usage = (tokens: number) => ({ question_tokens: tokens, token_limit: 50_000, token_reserve: 12_000 });

const BERT = { text: "BERT", entity_type: "Method", id: "method:test:bert", name: "BERT", kind_choices: [{ id: "task:test:bert", label: "Task", paper_count: 3 }] };

/** A research answer whose walk is recognisable by its neighbour names. */
function answer(tag: string, tokens: number, extra: Record<string, unknown> = {}): Events {
  const rows = [1, 2].map((i) => ({
    center_id: BERT.id,
    source_id: BERT.id,
    target_id: `dataset:test:${tag}${i}`,
    neighbor_id: `dataset:test:${tag}${i}`,
    neighbor_label: "Dataset",
    neighbor_name: `${tag} set ${i}`,
    relation: "EVALUATED_ON",
    support_count: 3 - i,
  }));
  const step = { step: 1, tool: "neighbors", args: { node_id: BERT.id }, rows, row_count: 2 };
  const nodes = [{ id: BERT.id, label: "Method", name: "BERT" }, ...rows.map((r) => ({ id: r.neighbor_id, label: "Dataset", name: r.neighbor_name }))];
  const final = {
    mode: "multi_hop",
    answer: `${tag} answer.`,
    plan: [{ tool: "neighbors", args: { node_id: BERT.id } }],
    steps: [step],
    linked: [BERT],
    subgraph: { nodes, edges: rows.map((r) => ({ source: BERT.id, target: r.neighbor_id, relation: r.relation })) },
    citations: [],
    ambiguous: [],
    faithfulness: { passed: true, errors: [] },
    usage: usage(tokens),
    ...extra,
  };
  return [["usage", usage(tokens)], ["final", final]];
}

const chat: Events = [
  ["status", { stage: "understanding" }],
  ["understood", { category: "small_talk" }],
  ["usage", usage(400)],
  ["token", { text: "Hello! Ask me about these papers." }],
  ["final", { mode: "chat", category: "small_talk", answer: "Hello! Ask me about these papers.", plan: [], steps: [], linked: [], citations: [], ambiguous: [], faithfulness: { passed: true, errors: [] }, usage: usage(600) }],
];

const turns = (page: Page) => page.getByTestId("ask-turn");
const canvas = (page: Page) => page.getByTestId("walk-node");
const meter = (page: Page) => page.getByTestId("ask-token-meter");

/** The question box ignores Enter while an answer is running, so wait for the last one to finish. */
async function ask(page: Page, question: string) {
  await expect(page.getByTestId("ask-stop")).toHaveCount(0);
  await page.getByTestId("ask-input").fill(question);
  await page.getByTestId("ask-input").press("Enter");
}
async function home(page: Page) {
  await page.goto("/");
  await expect(page.getByTestId("page-ask").getByTestId("ask-input")).toBeVisible({ timeout: 20_000 });
}
async function expectCanvas(page: Page, turn: number, tag: string) {
  await expect(turns(page).nth(turn)).toHaveClass(/is-selected/);
  await expect(canvas(page).filter({ hasText: `${tag} set 1` })).toHaveCount(1);
  await expect(canvas(page)).toHaveCount(3);
}

for (const how of ["click", "keyboard"] as const) {
  test(`a suggested follow-up moves the canvas to its own answer (${how})`, async ({ page }) => {
    const sent = await script(page, answer("First", 3000), answer("Second", 3000), answer("Third", 3000));
    await home(page);
    await ask(page, "Which datasets are used with BERT?");
    await expect(turns(page)).toHaveCount(1);
    await expect(canvas(page).filter({ hasText: "First set 1" })).toHaveCount(1);
    const press = async (button: ReturnType<Page["getByTestId"]>) => {
      if (how === "click") return button.click();
      await button.focus();
      await button.press("Enter");
    };
    await press(turns(page).nth(0).getByTestId("ask-followup").first());
    await expect(turns(page)).toHaveCount(2);
    await expectCanvas(page, 1, "Second");
    // A follow-up under an older answer, while the newer one is selected.
    await press(turns(page).nth(0).getByTestId("ask-followup").first());
    await expect(turns(page)).toHaveCount(3);
    await expectCanvas(page, 2, "Third");
    // A suggestion is a complete question, so it carries no history.
    expect(sent[1].history).toEqual([]);
    // Pointing at an older answer still shows that answer's walk.
    await turns(page).nth(0).locator(".msg-user").click();
    await expectCanvas(page, 0, "First");
  });
}

test("reading a name as the other kind moves the canvas and keeps how it was read", async ({ page }) => {
  const sent = await script(page, answer("First", 3000, { read_as: "Which datasets are used with BERT?" }), answer("Second", 3000));
  await home(page);
  await ask(page, "which datasets does it use?");
  await page.getByTestId("ask-kind-choice").click();
  await expect(turns(page)).toHaveCount(2);
  await expectCanvas(page, 1, "Second");
  expect(sent[1].question).toBe("Which datasets are used with BERT?");
  expect(sent[1].history).toEqual([]);
  expect(sent[1].resolved_overrides).toEqual({ BERT: "task:test:bert" });
  await expect(turns(page).nth(1).locator(".msg-user")).toHaveText("which datasets does it use?");
});

test("choosing a researcher moves the canvas to the new answer", async ({ page }) => {
  const choose: Events = [["ambiguous", { mode: "multi_hop", answer: "", plan: [], steps: [], linked: [], ambiguous: [{ slot: "Wei Zhang", query: "Wei Zhang", candidates: [{ id: "researcher:test:one", name: "Wei Zhang" }, { id: "researcher:test:two", name: "Wei Zhang" }] }] }]];
  await script(page, choose, answer("Chosen", 3000));
  await home(page);
  await ask(page, "What does Wei Zhang work on?");
  await page.getByTestId("ask-candidate").first().click();
  await expect(turns(page)).toHaveCount(2);
  await expectCanvas(page, 1, "Chosen");
});

test("an off-topic message gets a reply with no plan, check or evidence, and examples to ask", async ({ page }) => {
  const sent = await script(page, answer("First", 3000), chat, answer("Example", 3000));
  await home(page);
  await ask(page, "Which datasets are used with BERT?");
  await expect(canvas(page)).toHaveCount(3);
  await ask(page, "hello");
  const reply = turns(page).nth(1);
  await expect(reply.getByTestId("ask-chat-note")).toContainText("not based on graph data");
  await expect(reply).toContainText("Hello! Ask me about these papers.");
  await expect(reply.getByTestId("ask-trace")).toHaveCount(0);
  await expect(reply.getByTestId("faithfulness-badge")).toHaveCount(0);
  await expect(reply.getByTestId("see-evidence")).toHaveCount(0);
  await expect(canvas(page)).toHaveCount(0);
  await expect(page.getByTestId("ev-empty-text")).toContainText("does not use the graph");
  await expect(reply.getByTestId("ask-chat-example")).toHaveCount(3);
  await reply.getByTestId("ask-chat-example").first().click();
  await expect(turns(page)).toHaveCount(3);
  await expectCanvas(page, 2, "Example");
  expect(sent[2].history).toEqual([]);
});

test("a typed follow-up sends a minimal history and shows how it was read", async ({ page }) => {
  const readAs = "Which datasets are used with RoBERTa?";
  const sent = await script(page, answer("First", 3000), chat, answer("Second", 3200, { read_as: readAs }), answer("Third", 100));
  await home(page);
  await ask(page, "Which datasets are used with BERT?");
  await expect(turns(page)).toHaveCount(1);
  await expect(meter(page)).toHaveText("3K of 50K tokens");
  await ask(page, "hello");
  await expect(meter(page)).toHaveText("3.6K of 50K tokens");
  await ask(page, "and RoBERTa?");
  await expect(turns(page).nth(2).getByTestId("ask-read-as")).toContainText(`Read as: ${readAs}`);
  expect(sent[0].history).toEqual([]);
  expect(sent[0].tokens_used).toBe(0);
  // The off-topic exchange is left out; answers and rows never go, only three names at most.
  expect(sent[2].history).toEqual([{ question: "Which datasets are used with BERT?", results: ["First set 1", "First set 2"] }]);
  expect(sent[2].tokens_used).toBe(3600);
  await ask(page, "and now?");
  await expect.poll(() => sent.length).toBe(4);
  // The latest research question, in its complete form, not the words typed. These answers carry
  // no result context, as from an older server, so one earlier question goes, never more.
  expect(sent[3].history).toEqual([{ question: readAs, results: ["Second set 1", "Second set 2"] }]);
  await expect(meter(page)).toHaveText("6.9K of 50K tokens");
  await page.reload();
  await expect(meter(page)).toHaveText("6.9K of 50K tokens");
  await expect(turns(page).nth(2).getByTestId("ask-read-as")).toContainText(`Read as: ${readAs}`);
  await expect(turns(page).nth(1).getByTestId("ask-chat-note")).toBeVisible();
});

test("a long conversation sends three earlier questions at most, with what each returned", async ({ page }) => {
  const context = (n: number) => ({
    context: { entities: [{ id: `organization:T${n}`, name: `Org ${n}`, type: "Organization", rank: 1, value: n }], subjects: [], metric: "paper_count", filters: { venue: null, year_min: 2024, year_max: 2024 } },
  });
  const sent = await script(page, ...[1, 2, 3, 4, 5].map((n) => answer(`Turn${n}`, 100, context(n))));
  await home(page);
  for (let n = 1; n <= 5; n++) {
    await ask(page, `Question number ${n}?`);
    await expect(turns(page)).toHaveCount(n);
    await expect.poll(() => sent.length).toBe(n);
  }
  const history = sent[4].history as Array<Record<string, any>>;
  expect(history.map((h) => h.question)).toEqual(["Question number 2?", "Question number 3?", "Question number 4?"]);
  // What a follow-up refers to travels as IDs with names, so it is never looked up again by name.
  expect(history[2].entities).toEqual([{ id: "organization:T4", name: "Org 4", type: "Organization", rank: 1, value: 4 }]);
  expect(history[2].filters).toEqual({ venue: null, year_min: 2024, year_max: 2024 });
  expect(JSON.stringify(history)).not.toContain("answer.");
});

test("tokens spent before a failure, and on each retry, are counted", async ({ page }) => {
  await script(page, [["usage", usage(900)], ["error", { error: "boom" }]], answer("Again", 2000));
  await home(page);
  await ask(page, "Which datasets are used with BERT?");
  await expect(meter(page)).toHaveText("900 of 50K tokens");
  await page.getByTestId("ask-retry").click();
  await expect(canvas(page)).toHaveCount(3);
  await expect(turns(page)).toHaveCount(1);
  await expect(meter(page)).toHaveText("2.9K of 50K tokens");
});

test("a full conversation cannot ask again, and a new one can", async ({ page }) => {
  const sent = await script(page, answer("First", 38_000), answer("Second", 500), answer("Fresh", 1000));
  await home(page);
  await ask(page, "Which datasets are used with BERT?");
  await expect(meter(page)).toHaveText("38K of 50K tokens");
  // Exactly the reserve left: one more is allowed.
  await expect(page.getByTestId("ask-full")).toHaveCount(0);
  await ask(page, "and RoBERTa?");
  await expect(page.getByTestId("ask-full")).toContainText("This conversation is full");
  await expect(page.getByTestId("ask-input")).toBeDisabled();
  await expect(page.getByTestId("ask-submit")).toBeDisabled();
  await expect(turns(page).nth(1).getByTestId("ask-followup").first()).toBeDisabled();
  await expect(turns(page).nth(1).getByTestId("ask-kind-choice")).toBeDisabled();
  // The answers and their evidence stay.
  await turns(page).nth(0).locator(".msg-user").click();
  await expectCanvas(page, 0, "First");
  await page.getByTestId("ask-full").getByRole("button", { name: "Start a new conversation" }).click();
  await expect(page.getByTestId("ask-full")).toHaveCount(0);
  await ask(page, "Which datasets are used with BERT?");
  await expect(meter(page)).toHaveText("1K of 50K tokens");
  expect(sent[2].tokens_used).toBe(0);
});

test("a wrong rewrite can be replaced by the typed words", async ({ page }) => {
  const sent = await script(page, answer("First", 3000), answer("Second", 3000, { read_as: "Which datasets are used with BERT in robotics?" }), answer("Third", 3000));
  await home(page);
  await ask(page, "Which datasets are used in robotics?");
  await expect(turns(page)).toHaveCount(1);
  await ask(page, "Which datasets are used with BERT?");
  await turns(page).nth(1).getByTestId("ask-as-typed").click();
  await expect(turns(page)).toHaveCount(3);
  await expectCanvas(page, 2, "Third");
  expect(sent[2].question).toBe("Which datasets are used with BERT?");
  expect(sent[2].history).toEqual([]);
  await expect(turns(page).nth(2).getByTestId("ask-read-as")).toHaveCount(0);
});
