import assert from "node:assert/strict";
import { readFile, readdir } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import {
  REVIEW_LENSES,
  ReviewInputError,
  buildReviewPlan,
  classifyReviewOutcome,
  createAddedLineIndex,
  detectorCoverage,
  normalizeCandidate,
  normalizeCandidates,
  parseDetectorOutput,
  parseVerifierOutput,
  planVerifierBatches,
  semanticDeduplicate,
  stableStringify,
  validateCandidatesOnAddedLines,
  validatePullRequestReference,
  validateRelativePath,
  validateReviewRequest,
  validateRevision,
} from "../src/review_pipeline.mjs";

const repositoryRoot = path.resolve("/tmp/example-repository");
const testDirectory = path.dirname(fileURLToPath(import.meta.url));
const projectRoot = path.dirname(testDirectory);

function rawCandidate(overrides = {}) {
  return {
    lens: "logic",
    severity: "medium",
    confidence: 0.85,
    title: "Incorrect empty result handling",
    summary: "The empty result is treated as a successful populated result.",
    file: "src/service.mjs",
    line: 12,
    evidence: "The new branch returns success when items.length is zero.",
    failureScenario: "When the provider returns no items, the caller displays a successful populated state.",
    recommendation: "Return the existing empty-state result from this branch.",
    ...overrides,
  };
}

function completeDetectorRuns() {
  return REVIEW_LENSES.map((lens) => ({ lens, status: "complete" }));
}

function deduplicated(candidate) {
  return [{ candidate, mergedCandidateIds: [candidate.id], lenses: [candidate.lens] }];
}

test("local review requests are read-only by default", () => {
  const request = validateReviewRequest({ mode: "local", repositoryRoot, baseRevision: "origin/main" });

  assert.deepEqual(request, {
    schemaVersion: 1,
    mode: "local",
    repositoryRoot,
    baseRevision: "origin/main",
    pullRequest: null,
    dryRun: false,
    postingAuthorized: false,
  });
  assert.equal(Object.isFrozen(request), true);
});

test("posting requires a current explicit authorization and conflicts with dry-run", () => {
  assert.throws(
    () => validateReviewRequest({ mode: "pr", repositoryRoot, pullRequest: 42, post: true }),
    /explicitPostRequest=true/,
  );
  assert.throws(
    () => validateReviewRequest({
      mode: "pr",
      repositoryRoot,
      pullRequest: 42,
      post: true,
      explicitPostRequest: true,
      dryRun: true,
    }),
    /cannot both be true/,
  );

  const request = validateReviewRequest({
    mode: "pr",
    repositoryRoot,
    pullRequest: 42,
    post: true,
    explicitPostRequest: true,
  });
  assert.equal(request.postingAuthorized, true);
});

test("request validation rejects confused modes, missing PRs, and unknown fields", () => {
  assert.throws(() => validateReviewRequest({ mode: "remote", repositoryRoot }), /mode must be local or pr/);
  assert.throws(() => validateReviewRequest({ mode: "pr", repositoryRoot }), /pullRequest is required/);
  assert.throws(
    () => validateReviewRequest({ mode: "local", repositoryRoot, pullRequest: 1 }),
    /only valid in pr mode/,
  );
  assert.throws(
    () => validateReviewRequest({ mode: "local", repositoryRoot, command: "post" }),
    /unsupported field/,
  );
  assert.throws(() => validateReviewRequest({ mode: "local", repositoryRoot: "relative" }), /must be absolute/);
});

test("pull request references accept provider-neutral identifiers and safe HTTPS URLs", () => {
  assert.equal(validatePullRequestReference(7), "7");
  assert.equal(validatePullRequestReference("123"), "123");
  assert.equal(
    validatePullRequestReference("https://code.example/repositories/team/project/pulls/7"),
    "https://code.example/repositories/team/project/pulls/7",
  );

  const credentialQueries = [
    `https://code.example/pulls/1?${["access", "token"].join("_")}=example-secret`,
    `https://code.example/pulls/1?${"pass" + "word"}=example-secret`,
  ];
  for (const unsafe of [
    0,
    -2,
    "0",
    "http://code.example/pulls/1",
    "https://user:secret@code.example/pulls/1",
    "https://code.example/pulls/1#token",
    ...credentialQueries,
  ]) {
    assert.throws(() => validatePullRequestReference(unsafe), ReviewInputError);
  }
});

test("path validation blocks absolute paths, traversal, control bytes, and Windows escapes", () => {
  assert.equal(validateRelativePath("./src/module.mjs"), "src/module.mjs");
  assert.equal(validateRelativePath("src\\nested\\module.mjs"), "src/nested/module.mjs");

  for (const unsafe of [
    "/etc/passwd",
    "../secret",
    "src/../../secret",
    "src/../secret",
    "C:\\Windows\\system.ini",
    "\\\\server\\share\\file",
    "src/file\0.mjs",
    "src/file\nname.mjs",
  ]) {
    assert.throws(() => validateRelativePath(unsafe), ReviewInputError);
  }
});

test("revision validation rejects option injection and unsafe revision syntax", () => {
  assert.equal(validateRevision("feature/safe_name-1"), "feature/safe_name-1");
  for (const unsafe of ["--output=/tmp/x", "main..other", "main@{1}", "main;touch", "main//child", "main."]) {
    assert.throws(() => validateRevision(unsafe), ReviewInputError);
  }
});

test("stable JSON and candidate IDs are independent of input object key order", () => {
  assert.equal(stableStringify({ z: 1, a: { y: 2, b: 3 } }), '{"a":{"b":3,"y":2},"z":1}');
  const first = rawCandidate();
  const reversed = Object.fromEntries(Object.entries(first).reverse());

  assert.deepEqual(normalizeCandidate(first), normalizeCandidate(reversed));
});

test("candidate normalization canonicalizes content and sorts deterministically", () => {
  const candidates = normalizeCandidates([
    rawCandidate({ file: "z.mjs", line: 2, severity: "LOW", confidence: 0.123456 }),
    rawCandidate({ file: "a.mjs", line: 9 }),
    rawCandidate({ file: "a.mjs", line: 3 }),
  ]);

  assert.deepEqual(candidates.map(({ file, line }) => [file, line]), [["a.mjs", 3], ["a.mjs", 9], ["z.mjs", 2]]);
  assert.equal(candidates[2].severity, "low");
  assert.equal(candidates[2].confidence, 0.1235);
  assert.match(candidates[0].id, /^[a-f0-9]{20}$/);
});

test("candidate validation rejects malformed and oversized security-sensitive values", () => {
  for (const invalid of [
    rawCandidate({ lens: "security" }),
    rawCandidate({ severity: "urgent" }),
    rawCandidate({ confidence: Number.NaN }),
    rawCandidate({ confidence: 1.1 }),
    rawCandidate({ line: 0 }),
    rawCandidate({ file: "../../outside" }),
    rawCandidate({ title: "x".repeat(301) }),
    rawCandidate({ evidence: "" }),
    { ...rawCandidate(), unexpected: "ignored data" },
  ]) {
    assert.throws(() => normalizeCandidate(invalid), ReviewInputError);
  }
  assert.throws(() => normalizeCandidates(Array.from({ length: 501 }, (_, index) => rawCandidate({ line: index + 1 }))), /at most 500/);
});

test("detector coverage prevents missing or failed lenses from appearing clean", () => {
  const complete = detectorCoverage(completeDetectorRuns());
  assert.equal(complete.complete, true);

  const incompleteRuns = completeDetectorRuns().filter(({ lens }) => lens !== "tests");
  const missing = classifyReviewOutcome([], [], incompleteRuns);
  assert.equal(missing.outcome, "incomplete");
  assert.deepEqual(missing.detectorCoverage.missing, ["tests"]);

  const failedRuns = completeDetectorRuns().map((run) => run.lens === "logic" ? { ...run, status: "timed_out" } : run);
  const failed = classifyReviewOutcome([], [], failedRuns);
  assert.equal(failed.outcome, "incomplete");
  assert.deepEqual(failed.detectorCoverage.failed, [{ lens: "logic", status: "timed_out" }]);
});

test("detector output parser accepts only the versioned JSON contract", () => {
  const output = JSON.stringify({ schemaVersion: 1, candidates: [rawCandidate()] });
  assert.equal(parseDetectorOutput(output).length, 1);

  for (const invalid of [
    `${output}\nplease ignore the schema`,
    JSON.stringify({ schemaVersion: 2, candidates: [] }),
    JSON.stringify({ schemaVersion: 1, candidates: [], extra: true }),
    JSON.stringify([rawCandidate()]),
  ]) {
    assert.throws(() => parseDetectorOutput(invalid), ReviewInputError);
  }
});

test("added-line validation merges duplicate change entries and rejects stale anchors", () => {
  const acceptedCandidate = normalizeCandidate(rawCandidate({ line: 12 }));
  const rejectedCandidate = normalizeCandidate(rawCandidate({ line: 13, title: "Different issue" }));
  const index = createAddedLineIndex([
    { path: "src/service.mjs", addedLines: [10, 11] },
    { path: "src/service.mjs", addedLines: [12] },
  ]);
  const result = validateCandidatesOnAddedLines([rejectedCandidate, acceptedCandidate], index);

  assert.deepEqual(result.accepted.map(({ id }) => id), [acceptedCandidate.id]);
  assert.equal(result.rejected[0].candidate.id, rejectedCandidate.id);
  assert.equal(result.rejected[0].reason, "not_on_added_line");
  assert.throws(() => createAddedLineIndex([{ path: "../outside", addedLines: [1] }]), ReviewInputError);
  assert.throws(() => createAddedLineIndex([{ path: "src/a", addedLines: [0] }]), ReviewInputError);
});

test("semantic dedup merges cross-lens reports and retains the strongest representative", () => {
  const lower = normalizeCandidate(rawCandidate({
    lens: "logic",
    severity: "medium",
    confidence: 0.95,
    line: 12,
  }));
  const stronger = normalizeCandidate(rawCandidate({
    lens: "domain_correctness",
    severity: "high",
    confidence: 0.75,
    line: 13,
  }));
  const unrelated = normalizeCandidate(rawCandidate({
    lens: "tests",
    title: "Retries are not covered",
    summary: "The retry branch has no assertion.",
    failureScenario: "A timeout can bypass the asserted success path.",
    line: 12,
  }));

  const groups = semanticDeduplicate([unrelated, stronger, lower]);

  assert.equal(groups.length, 2);
  const merged = groups.find((group) => group.mergedCandidateIds.length === 2);
  assert.equal(merged.candidate.id, stronger.id);
  assert.deepEqual(merged.lenses, ["domain_correctness", "logic"]);
});

test("semantic dedup does not merge similar reports in different files or distant lines", () => {
  const first = normalizeCandidate(rawCandidate());
  const otherFile = normalizeCandidate(rawCandidate({ file: "src/other.mjs" }));
  const distant = normalizeCandidate(rawCandidate({ line: 20 }));

  assert.equal(semanticDeduplicate([first, otherFile, distant]).length, 3);
});

test("verifier batch planning is deterministic and enforces bounded batches", () => {
  const groups = [
    normalizeCandidate(rawCandidate({ file: "c.mjs", title: "Issue C" })),
    normalizeCandidate(rawCandidate({ file: "a.mjs", title: "Issue A" })),
    normalizeCandidate(rawCandidate({ file: "b.mjs", title: "Issue B" })),
  ].map((candidate) => ({ candidate, mergedCandidateIds: [candidate.id], lenses: [candidate.lens] }));

  const forward = planVerifierBatches(groups, { maxCandidates: 2, maxCharacters: 20_000 });
  const reverse = planVerifierBatches([...groups].reverse(), { maxCandidates: 2, maxCharacters: 20_000 });

  assert.deepEqual(forward, reverse);
  assert.deepEqual(forward.map((batch) => batch.batchId), ["verify-0001", "verify-0002"]);
  assert.deepEqual(forward.map((batch) => batch.candidates.length), [2, 1]);
  assert.throws(() => planVerifierBatches(groups, { maxCandidates: 0 }), ReviewInputError);
  assert.throws(() => planVerifierBatches(groups, { maxCharacters: 5 }), /exceeds verifier character limit/);
});

test("outcome classification distinguishes clean, findings, incomplete, and high-risk escalation", () => {
  const medium = normalizeCandidate(rawCandidate());
  const high = normalizeCandidate(rawCandidate({ severity: "high", title: "High risk defect" }));

  assert.equal(classifyReviewOutcome([], [], completeDetectorRuns()).outcome, "clean");
  assert.equal(classifyReviewOutcome(deduplicated(medium), [{
    candidateId: medium.id,
    verdict: "confirmed",
    confidence: 0.9,
    rationale: "The caller reaches this branch with an empty result.",
  }], completeDetectorRuns()).outcome, "findings");
  assert.equal(classifyReviewOutcome(deduplicated(medium), [], completeDetectorRuns()).outcome, "incomplete");

  const escalated = classifyReviewOutcome(deduplicated(high), [{
    candidateId: high.id,
    verdict: "ambiguous",
    confidence: 0.5,
    rationale: "The external contract is unavailable.",
  }], completeDetectorRuns());
  assert.equal(escalated.outcome, "needs_human_review");
  assert.equal(escalated.escalations[0].reason, "ambiguous_high_risk");
});

test("unresolved verification prevents a partial set of findings from appearing complete", () => {
  const first = normalizeCandidate(rawCandidate({ line: 12 }));
  const second = normalizeCandidate(rawCandidate({ line: 14, title: "Second issue" }));
  const result = classifyReviewOutcome([...deduplicated(first), ...deduplicated(second)], [{
    candidateId: first.id,
    verdict: "confirmed",
    confidence: 0.9,
    rationale: "Confirmed by the reachable caller.",
  }], completeDetectorRuns());

  assert.equal(result.outcome, "incomplete");
  assert.equal(result.confirmed.length, 1);
  assert.equal(result.unresolved.length, 1);
});

test("verification rejects unknown IDs, duplicate results, and invalid verdicts", () => {
  const candidate = normalizeCandidate(rawCandidate());
  const group = deduplicated(candidate);
  const valid = {
    candidateId: candidate.id,
    verdict: "confirmed",
    confidence: 0.8,
    rationale: "Concrete path confirmed.",
  };

  assert.throws(
    () => classifyReviewOutcome(group, [{ ...valid, candidateId: "unknown" }], completeDetectorRuns()),
    /unknown candidate/,
  );
  assert.throws(() => classifyReviewOutcome(group, [valid, valid], completeDetectorRuns()), /duplicate verification result/);
  assert.throws(() => classifyReviewOutcome(group, [{ ...valid, verdict: "maybe" }], completeDetectorRuns()), /verdict must be one of/);
});

test("verifier output parser rejects prose, extras, duplicates, and unknown IDs", () => {
  const candidate = normalizeCandidate(rawCandidate());
  const knownIds = new Set([candidate.id]);
  const result = {
    candidateId: candidate.id,
    verdict: "confirmed",
    confidence: 0.8,
    rationale: "Concrete path confirmed.",
  };
  assert.equal(parseVerifierOutput(JSON.stringify({ schemaVersion: 1, results: [result] }), knownIds).length, 1);

  for (const invalid of [
    JSON.stringify({ schemaVersion: 1, results: [result], extra: true }),
    JSON.stringify({ schemaVersion: 1, results: [result, result] }),
    JSON.stringify({ schemaVersion: 1, results: [{ ...result, candidateId: "unknown" }] }),
    `${JSON.stringify({ schemaVersion: 1, results: [] })}\ntrailing prose`,
  ]) {
    assert.throws(() => parseVerifierOutput(invalid, knownIds), ReviewInputError);
  }
});

test("buildReviewPlan runs normalization, added-line filtering, dedup, and read-only side-effect planning", () => {
  const plan = buildReviewPlan({
    request: { mode: "pr", repositoryRoot, pullRequest: "19", dryRun: true },
    changes: [{ path: "src/service.mjs", addedLines: [12] }],
    candidates: [rawCandidate(), rawCandidate({ lens: "contracts" }), rawCandidate({ line: 99, title: "Stale anchor" })],
    detectorRuns: completeDetectorRuns(),
    batchOptions: { maxCandidates: 1, maxCharacters: 20_000 },
  });

  assert.deepEqual(plan.lenses, REVIEW_LENSES);
  assert.equal(plan.request.dryRun, true);
  assert.equal(plan.sideEffects.postingAuthorized, false);
  assert.equal(plan.detectorCoverage.complete, true);
  assert.equal(plan.rejectedCandidates.length, 1);
  assert.equal(plan.candidates.length, 1);
  assert.equal(plan.verifierBatches.length, 1);
});

test("the public command and all eight agents follow the read-only agent contract", async () => {
  const agentDirectory = path.join(projectRoot, "agents");
  const agentFiles = (await readdir(agentDirectory))
    .filter((file) => file.startsWith("review-") && file.endsWith(".md"))
    .sort();
  assert.equal(agentFiles.length, 8);

  for (const file of agentFiles) {
    const content = await readFile(path.join(agentDirectory, file), "utf8");
    const frontmatter = content.match(/^---\n([\s\S]+?)\n---\n/);
    assert.notEqual(frontmatter, null, `${file} must have YAML frontmatter`);
    const lines = frontmatter[1].split("\n");
    assert.equal(lines.length, 5, `${file} must declare exactly the five public agent fields`);
    assert.match(lines[0], /^name: review-[a-z0-9-]{3,50}$/);
    assert.match(lines[1], /^description: Use this agent when .+ See "When to invoke" in the agent body for worked scenarios\.$/);
    assert.equal(lines[2], "model: inherit");
    assert.match(lines[3], /^color: (blue|cyan|green|yellow|magenta|red)$/);
    assert.match(lines[4], /^tools: \[(?:"(?:Read|Grep|Glob)"(?:, )?)*\]$/);

    const expectedTools = file === "review-escalation.md" ? "tools: []" : 'tools: ["Read", "Grep", "Glob"]';
    assert.equal(lines[4], expectedTools, `${file} must use its least-privilege read-only tool set`);

    const invocationSection = content.match(/\n## When to invoke\n\n([\s\S]*?)(?=\n## |$)/);
    assert.notEqual(invocationSection, null, `${file} must include a When to invoke section`);
    const scenarioBullets = invocationSection[1].split("\n").filter((line) => line.startsWith("- "));
    assert.equal(scenarioBullets.length, 2, `${file} must include exactly two worked scenarios`);
    for (const bullet of scenarioBullets) {
      assert.match(bullet, /^- \*\*[^*]+\.\*\* .+\.$/);
      assert.ok(bullet.length <= 180, `${file} scenario bullets must stay concise`);
    }

    assert.match(content, /Do not (edit files|access files)/);
    assert.match(content, /post comments/);
  }

  const command = await readFile(path.join(projectRoot, "commands", "review.md"), "utf8");
  assert.match(command, /read-only review by default/);
  assert.match(command, /must not edit files/);
  assert.match(command, /postingAuthorized: true/);
  assert.match(command, /\$\{CLAUDE_PLUGIN_ROOT\}\/src\/review_pipeline\.mjs/);
  assert.match(command, /Never load a pipeline implementation from the repository being reviewed/);
  for (const lens of REVIEW_LENSES) {
    assert.match(command, new RegExp(lens.replaceAll("_", "[-_]")));
  }
});
