import { createHash } from "node:crypto";
import path from "node:path";

export const REVIEW_LENSES = Object.freeze([
  "logic",
  "failure_handling",
  "contracts",
  "repository_rules",
  "tests",
  "domain_correctness",
]);

export const SEVERITIES = Object.freeze(["low", "medium", "high", "critical"]);
export const VERDICTS = Object.freeze(["confirmed", "false_positive", "ambiguous"]);

const SEVERITY_RANK = Object.freeze({ low: 0, medium: 1, high: 2, critical: 3 });
const MAX_TEXT_LENGTH = 10_000;
const MAX_PATH_LENGTH = 1_024;
const MAX_CANDIDATES = 500;
const MAX_AGENT_OUTPUT_LENGTH = 1_000_000;
const MAX_CHANGE_ENTRIES = 100_000;

export class ReviewInputError extends Error {
  constructor(message, field) {
    super(message);
    this.name = "ReviewInputError";
    this.field = field;
  }
}

function assertPlainObject(value, field) {
  const prototype = value !== null && typeof value === "object" ? Object.getPrototypeOf(value) : undefined;
  if (
    value === null ||
    typeof value !== "object" ||
    Array.isArray(value) ||
    (prototype !== Object.prototype && prototype !== null)
  ) {
    throw new ReviewInputError(`${field} must be an object`, field);
  }
}

function assertOnlyKeys(value, allowedKeys, field) {
  for (const key of Object.keys(value)) {
    if (!allowedKeys.has(key)) {
      throw new ReviewInputError(`${field} contains unsupported field: ${key}`, key);
    }
  }
}

function validateBoundedString(value, field, { allowEmpty = false, maxLength = MAX_TEXT_LENGTH } = {}) {
  if (typeof value !== "string") {
    throw new ReviewInputError(`${field} must be a string`, field);
  }
  if (value.includes("\0")) {
    throw new ReviewInputError(`${field} must not contain a null byte`, field);
  }
  const normalized = value.replace(/\r\n?/g, "\n").trim();
  if (!allowEmpty && normalized.length === 0) {
    throw new ReviewInputError(`${field} must not be empty`, field);
  }
  if (normalized.length > maxLength) {
    throw new ReviewInputError(`${field} exceeds ${maxLength} characters`, field);
  }
  return normalized;
}

export function validateRelativePath(value, field = "path") {
  const candidate = validateBoundedString(value, field, { maxLength: MAX_PATH_LENGTH }).replaceAll("\\", "/");
  if (/[\u0000-\u001f\u007f]/.test(candidate)) {
    throw new ReviewInputError(`${field} must not contain control characters`, field);
  }
  if (candidate.startsWith("/") || /^[A-Za-z]:\//.test(candidate)) {
    throw new ReviewInputError(`${field} must be repository-relative`, field);
  }
  const normalized = path.posix.normalize(candidate);
  if (normalized === "." || normalized === ".." || normalized.startsWith("../")) {
    throw new ReviewInputError(`${field} must stay inside the repository`, field);
  }
  if (candidate.split("/").includes("..")) {
    throw new ReviewInputError(`${field} must not contain parent traversal`, field);
  }
  return normalized.replace(/^\.\//, "");
}

export function validateRepositoryRoot(value) {
  const root = validateBoundedString(value, "repositoryRoot", { maxLength: MAX_PATH_LENGTH });
  if (/[\u0000-\u001f\u007f]/.test(root)) {
    throw new ReviewInputError("repositoryRoot must not contain control characters", "repositoryRoot");
  }
  if (!path.isAbsolute(root)) {
    throw new ReviewInputError("repositoryRoot must be absolute", "repositoryRoot");
  }
  return path.resolve(root);
}

export function validateRevision(value, field = "baseRevision") {
  const revision = validateBoundedString(value, field, { maxLength: 200 });
  if (
    revision.startsWith("-") ||
    revision.endsWith(".") ||
    revision.includes("..") ||
    revision.includes("@{") ||
    revision.includes("//") ||
    !/^[A-Za-z0-9][A-Za-z0-9._/-]*$/.test(revision)
  ) {
    throw new ReviewInputError(`${field} is not a safe revision`, field);
  }
  return revision;
}

export function validatePullRequestReference(value) {
  if (typeof value === "number") {
    if (!Number.isSafeInteger(value) || value < 1) {
      throw new ReviewInputError("pullRequest must be a positive integer or HTTPS URL", "pullRequest");
    }
    return String(value);
  }

  const reference = validateBoundedString(value, "pullRequest", { maxLength: 2_048 });
  if (/^[1-9]\d*$/.test(reference)) {
    return reference;
  }

  let parsed;
  try {
    parsed = new URL(reference);
  } catch {
    throw new ReviewInputError("pullRequest must be a positive integer or HTTPS URL", "pullRequest");
  }
  if (parsed.protocol !== "https:" || parsed.username || parsed.password || parsed.hash || parsed.search) {
    throw new ReviewInputError("pullRequest URL must be HTTPS and contain no credentials, query, or fragment", "pullRequest");
  }
  return parsed.toString();
}

export function validateReviewRequest(rawRequest) {
  assertPlainObject(rawRequest, "request");
  const allowedKeys = new Set([
    "mode",
    "repositoryRoot",
    "baseRevision",
    "pullRequest",
    "dryRun",
    "post",
    "explicitPostRequest",
  ]);
  assertOnlyKeys(rawRequest, allowedKeys, "request");

  const mode = rawRequest.mode ?? "local";
  if (mode !== "local" && mode !== "pr") {
    throw new ReviewInputError("mode must be local or pr", "mode");
  }
  const dryRun = rawRequest.dryRun ?? false;
  const post = rawRequest.post ?? false;
  const explicitPostRequest = rawRequest.explicitPostRequest ?? false;
  if (typeof dryRun !== "boolean" || typeof post !== "boolean" || typeof explicitPostRequest !== "boolean") {
    throw new ReviewInputError("dryRun, post, and explicitPostRequest must be booleans", "request");
  }
  if (post && !explicitPostRequest) {
    throw new ReviewInputError("posting requires explicitPostRequest=true", "explicitPostRequest");
  }
  if (post && dryRun) {
    throw new ReviewInputError("post and dryRun cannot both be true", "post");
  }
  if (mode === "local" && rawRequest.pullRequest !== undefined) {
    throw new ReviewInputError("pullRequest is only valid in pr mode", "pullRequest");
  }
  if (mode === "pr" && rawRequest.pullRequest === undefined) {
    throw new ReviewInputError("pullRequest is required in pr mode", "pullRequest");
  }

  return Object.freeze({
    schemaVersion: 1,
    mode,
    repositoryRoot: validateRepositoryRoot(rawRequest.repositoryRoot),
    baseRevision: rawRequest.baseRevision === undefined ? null : validateRevision(rawRequest.baseRevision),
    pullRequest: mode === "pr" ? validatePullRequestReference(rawRequest.pullRequest) : null,
    dryRun,
    postingAuthorized: post && explicitPostRequest,
  });
}

function stableClone(value) {
  if (Array.isArray(value)) {
    return value.map(stableClone);
  }
  if (value !== null && typeof value === "object") {
    return Object.fromEntries(Object.keys(value).sort().map((key) => [key, stableClone(value[key])]));
  }
  return value;
}

export function stableStringify(value) {
  return JSON.stringify(stableClone(value));
}

function normalizeSeverity(value) {
  if (typeof value !== "string" || !SEVERITIES.includes(value.toLowerCase())) {
    throw new ReviewInputError(`severity must be one of: ${SEVERITIES.join(", ")}`, "severity");
  }
  return value.toLowerCase();
}

function normalizeConfidence(value) {
  if (typeof value !== "number" || !Number.isFinite(value) || value < 0 || value > 1) {
    throw new ReviewInputError("confidence must be a finite number from 0 to 1", "confidence");
  }
  return Number(value.toFixed(4));
}

function normalizeLine(value) {
  if (!Number.isSafeInteger(value) || value < 1) {
    throw new ReviewInputError("line must be a positive integer", "line");
  }
  return value;
}

export function normalizeCandidate(rawCandidate) {
  assertPlainObject(rawCandidate, "candidate");
  assertOnlyKeys(rawCandidate, new Set([
    "lens",
    "severity",
    "confidence",
    "title",
    "summary",
    "file",
    "line",
    "evidence",
    "failureScenario",
    "recommendation",
  ]), "candidate");
  const lens = validateBoundedString(rawCandidate.lens, "lens", { maxLength: 100 }).toLowerCase();
  if (!REVIEW_LENSES.includes(lens)) {
    throw new ReviewInputError(`lens must be one of: ${REVIEW_LENSES.join(", ")}`, "lens");
  }

  const normalized = {
    schemaVersion: 1,
    lens,
    severity: normalizeSeverity(rawCandidate.severity),
    confidence: normalizeConfidence(rawCandidate.confidence),
    title: validateBoundedString(rawCandidate.title, "title", { maxLength: 300 }),
    summary: validateBoundedString(rawCandidate.summary, "summary"),
    file: validateRelativePath(rawCandidate.file, "file"),
    line: normalizeLine(rawCandidate.line),
    evidence: validateBoundedString(rawCandidate.evidence, "evidence"),
    failureScenario: validateBoundedString(rawCandidate.failureScenario, "failureScenario"),
    recommendation: validateBoundedString(rawCandidate.recommendation, "recommendation"),
  };
  const id = createHash("sha256").update(stableStringify(normalized)).digest("hex").slice(0, 20);
  return Object.freeze({ id, ...normalized });
}

export function normalizeCandidates(rawCandidates) {
  if (!Array.isArray(rawCandidates)) {
    throw new ReviewInputError("candidates must be an array", "candidates");
  }
  if (rawCandidates.length > MAX_CANDIDATES) {
    throw new ReviewInputError(`candidates must contain at most ${MAX_CANDIDATES} entries`, "candidates");
  }
  return rawCandidates.map(normalizeCandidate).sort(compareCandidates);
}

function parseAgentJson(output, field) {
  const serialized = validateBoundedString(output, field, { maxLength: MAX_AGENT_OUTPUT_LENGTH });
  let parsed;
  try {
    parsed = JSON.parse(serialized);
  } catch {
    throw new ReviewInputError(`${field} must contain exactly one valid JSON value`, field);
  }
  assertPlainObject(parsed, field);
  return parsed;
}

export function parseDetectorOutput(output) {
  const parsed = parseAgentJson(output, "detectorOutput");
  assertOnlyKeys(parsed, new Set(["schemaVersion", "candidates"]), "detectorOutput");
  if (parsed.schemaVersion !== 1) {
    throw new ReviewInputError("detectorOutput.schemaVersion must be 1", "schemaVersion");
  }
  return normalizeCandidates(parsed.candidates);
}

function compareCandidates(left, right) {
  return (
    compareStrings(left.file, right.file) ||
    left.line - right.line ||
    SEVERITY_RANK[right.severity] - SEVERITY_RANK[left.severity] ||
    right.confidence - left.confidence ||
    compareStrings(left.lens, right.lens) ||
    compareStrings(left.id, right.id)
  );
}

function compareStrings(left, right) {
  return left < right ? -1 : left > right ? 1 : 0;
}

export function createAddedLineIndex(changes) {
  if (!Array.isArray(changes)) {
    throw new ReviewInputError("changes must be an array", "changes");
  }
  if (changes.length > MAX_CHANGE_ENTRIES) {
    throw new ReviewInputError(`changes must contain at most ${MAX_CHANGE_ENTRIES} entries`, "changes");
  }
  const index = new Map();
  for (const [entryIndex, change] of changes.entries()) {
    assertPlainObject(change, `changes[${entryIndex}]`);
    assertOnlyKeys(change, new Set(["path", "addedLines"]), `changes[${entryIndex}]`);
    const file = validateRelativePath(change.path, `changes[${entryIndex}].path`);
    if (!Array.isArray(change.addedLines)) {
      throw new ReviewInputError(`changes[${entryIndex}].addedLines must be an array`, `changes[${entryIndex}].addedLines`);
    }
    const lines = index.get(file) ?? new Set();
    for (const line of change.addedLines) {
      lines.add(normalizeLine(line));
    }
    index.set(file, lines);
  }
  return index;
}

export function validateCandidatesOnAddedLines(candidates, changes) {
  if (!Array.isArray(candidates)) {
    throw new ReviewInputError("candidates must be an array", "candidates");
  }
  const index = changes instanceof Map ? changes : createAddedLineIndex(changes);
  const accepted = [];
  const rejected = [];
  for (const candidate of candidates) {
    const lines = index.get(candidate.file);
    if (lines?.has(candidate.line)) {
      accepted.push(candidate);
    } else {
      rejected.push({ candidate, reason: "not_on_added_line" });
    }
  }
  return { accepted: accepted.sort(compareCandidates), rejected: rejected.sort((a, b) => compareCandidates(a.candidate, b.candidate)) };
}

const STOP_WORDS = new Set([
  "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "in", "is", "it", "of", "on", "or", "that", "the", "this", "to", "with",
]);

function semanticTokens(candidate) {
  const source = `${candidate.title} ${candidate.summary} ${candidate.failureScenario}`.toLowerCase();
  return new Set(
    source
      .normalize("NFKC")
      .replace(/[^\p{L}\p{N}_]+/gu, " ")
      .split(/\s+/)
      .filter((token) => token.length > 1 && !STOP_WORDS.has(token)),
  );
}

function jaccard(left, right) {
  const union = new Set([...left, ...right]);
  if (union.size === 0) return 1;
  let intersection = 0;
  for (const token of left) {
    if (right.has(token)) intersection += 1;
  }
  return intersection / union.size;
}

function candidatesAreSemanticDuplicates(left, leftTokens, right, rightTokens, threshold) {
  if (left.file !== right.file || Math.abs(left.line - right.line) > 3) return false;
  return jaccard(leftTokens, rightTokens) >= threshold;
}

function preferredCandidate(left, right) {
  return (
    SEVERITY_RANK[left.severity] > SEVERITY_RANK[right.severity] ||
    (left.severity === right.severity && left.confidence > right.confidence) ||
    (left.severity === right.severity && left.confidence === right.confidence && compareStrings(left.id, right.id) < 0)
  )
    ? left
    : right;
}

export function semanticDeduplicate(candidates, { similarityThreshold = 0.72 } = {}) {
  if (!Array.isArray(candidates)) {
    throw new ReviewInputError("candidates must be an array", "candidates");
  }
  if (typeof similarityThreshold !== "number" || similarityThreshold < 0 || similarityThreshold > 1) {
    throw new ReviewInputError("similarityThreshold must be from 0 to 1", "similarityThreshold");
  }

  const groups = [];
  const entries = [...candidates]
    .sort(compareCandidates)
    .map((candidate) => ({ candidate, tokens: semanticTokens(candidate) }));
  for (const entry of entries) {
    const group = groups.find((item) => item.members.some((member) => candidatesAreSemanticDuplicates(
      entry.candidate,
      entry.tokens,
      member.candidate,
      member.tokens,
      similarityThreshold,
    )));
    if (group) {
      group.members.push(entry);
      group.representative = preferredCandidate(group.representative, entry.candidate);
    } else {
      groups.push({ representative: entry.candidate, members: [entry] });
    }
  }

  return groups
    .map((group) => ({
      candidate: group.representative,
      mergedCandidateIds: group.members.map((member) => member.candidate.id).sort(),
      lenses: [...new Set(group.members.map((member) => member.candidate.lens))].sort(),
    }))
    .sort((left, right) => compareCandidates(left.candidate, right.candidate));
}

export function planVerifierBatches(deduplicatedCandidates, { maxCandidates = 20, maxCharacters = 60_000 } = {}) {
  if (!Array.isArray(deduplicatedCandidates)) {
    throw new ReviewInputError("deduplicatedCandidates must be an array", "deduplicatedCandidates");
  }
  if (!Number.isSafeInteger(maxCandidates) || maxCandidates < 1 || !Number.isSafeInteger(maxCharacters) || maxCharacters < 1) {
    throw new ReviewInputError("batch limits must be positive integers", "batchLimits");
  }

  const ordered = [...deduplicatedCandidates].sort((left, right) => compareCandidates(left.candidate, right.candidate));
  const batches = [];
  let current = [];
  let currentCharacters = 0;
  for (const item of ordered) {
    const serializedLength = stableStringify(item).length;
    if (serializedLength > maxCharacters) {
      throw new ReviewInputError(`candidate ${item.candidate.id} exceeds verifier character limit`, "maxCharacters");
    }
    if (current.length > 0 && (current.length >= maxCandidates || currentCharacters + serializedLength > maxCharacters)) {
      batches.push(current);
      current = [];
      currentCharacters = 0;
    }
    current.push(item);
    currentCharacters += serializedLength;
  }
  if (current.length > 0) batches.push(current);

  return batches.map((items, index) => Object.freeze({
    schemaVersion: 1,
    batchId: `verify-${String(index + 1).padStart(4, "0")}`,
    candidateIds: items.map((item) => item.candidate.id),
    candidates: items,
  }));
}

export function normalizeVerificationResult(rawResult, knownCandidateIds) {
  assertPlainObject(rawResult, "verificationResult");
  assertOnlyKeys(
    rawResult,
    new Set(["candidateId", "verdict", "confidence", "rationale"]),
    "verificationResult",
  );
  const candidateId = validateBoundedString(rawResult.candidateId, "candidateId", { maxLength: 64 });
  if (!(knownCandidateIds instanceof Set) || !knownCandidateIds.has(candidateId)) {
    throw new ReviewInputError(`verification references unknown candidate: ${candidateId}`, "candidateId");
  }
  const verdict = validateBoundedString(rawResult.verdict, "verdict", { maxLength: 30 }).toLowerCase();
  if (!VERDICTS.includes(verdict)) {
    throw new ReviewInputError(`verdict must be one of: ${VERDICTS.join(", ")}`, "verdict");
  }
  return Object.freeze({
    schemaVersion: 1,
    candidateId,
    verdict,
    confidence: normalizeConfidence(rawResult.confidence),
    rationale: validateBoundedString(rawResult.rationale, "rationale"),
  });
}

export function parseVerifierOutput(output, knownCandidateIds) {
  const parsed = parseAgentJson(output, "verifierOutput");
  assertOnlyKeys(parsed, new Set(["schemaVersion", "results"]), "verifierOutput");
  if (parsed.schemaVersion !== 1) {
    throw new ReviewInputError("verifierOutput.schemaVersion must be 1", "schemaVersion");
  }
  if (!Array.isArray(parsed.results)) {
    throw new ReviewInputError("verifierOutput.results must be an array", "results");
  }
  const seen = new Set();
  return parsed.results.map((result) => {
    const normalized = normalizeVerificationResult(result, knownCandidateIds);
    if (seen.has(normalized.candidateId)) {
      throw new ReviewInputError(`duplicate verification result for candidate: ${normalized.candidateId}`, "candidateId");
    }
    seen.add(normalized.candidateId);
    return normalized;
  });
}

export function detectorCoverage(rawRuns) {
  if (!Array.isArray(rawRuns)) {
    throw new ReviewInputError("detectorRuns must be an array", "detectorRuns");
  }
  const allowedStatuses = new Set(["complete", "failed", "invalid", "timed_out"]);
  const statusByLens = new Map();
  for (const [index, rawRun] of rawRuns.entries()) {
    assertPlainObject(rawRun, `detectorRuns[${index}]`);
    assertOnlyKeys(rawRun, new Set(["lens", "status"]), `detectorRuns[${index}]`);
    const lens = validateBoundedString(rawRun.lens, `detectorRuns[${index}].lens`, { maxLength: 40 });
    const status = validateBoundedString(rawRun.status, `detectorRuns[${index}].status`, { maxLength: 20 });
    if (!REVIEW_LENSES.includes(lens) || !allowedStatuses.has(status)) {
      throw new ReviewInputError("detector run has an unsupported lens or status", `detectorRuns[${index}]`);
    }
    if (statusByLens.has(lens)) {
      throw new ReviewInputError(`duplicate detector run for lens: ${lens}`, "detectorRuns");
    }
    statusByLens.set(lens, status);
  }
  const missing = REVIEW_LENSES.filter((lens) => !statusByLens.has(lens));
  const failed = REVIEW_LENSES.filter((lens) => statusByLens.has(lens) && statusByLens.get(lens) !== "complete")
    .map((lens) => ({ lens, status: statusByLens.get(lens) }));
  return Object.freeze({
    complete: missing.length === 0 && failed.length === 0,
    completed: REVIEW_LENSES.filter((lens) => statusByLens.get(lens) === "complete"),
    failed,
    missing,
  });
}

export function classifyReviewOutcome(deduplicatedCandidates, rawVerificationResults, detectorRuns) {
  if (!Array.isArray(deduplicatedCandidates) || !Array.isArray(rawVerificationResults)) {
    throw new ReviewInputError("candidates and verification results must be arrays", "reviewOutcome");
  }
  const candidateById = new Map(deduplicatedCandidates.map((item) => [item.candidate.id, item.candidate]));
  const coverage = detectorCoverage(detectorRuns);
  const knownIds = new Set(candidateById.keys());
  const resultById = new Map();
  for (const rawResult of rawVerificationResults) {
    const result = normalizeVerificationResult(rawResult, knownIds);
    if (resultById.has(result.candidateId)) {
      throw new ReviewInputError(`duplicate verification result for candidate: ${result.candidateId}`, "candidateId");
    }
    resultById.set(result.candidateId, result);
  }

  const confirmed = [];
  const dismissed = [];
  const escalations = [];
  const unresolved = [];
  for (const [candidateId, candidate] of candidateById) {
    const verification = resultById.get(candidateId);
    if (!verification) {
      unresolved.push({ candidate, reason: "missing_verification" });
    } else if (verification.verdict === "confirmed") {
      confirmed.push({ candidate, verification });
    } else if (verification.verdict === "false_positive") {
      dismissed.push({ candidate, verification });
    } else if (SEVERITY_RANK[candidate.severity] >= SEVERITY_RANK.high) {
      escalations.push({ candidate, verification, reason: "ambiguous_high_risk" });
    } else {
      unresolved.push({ candidate, verification, reason: "ambiguous" });
    }
  }

  const outcome = escalations.length > 0
    ? "needs_human_review"
    : !coverage.complete || unresolved.length > 0
      ? "incomplete"
      : confirmed.length > 0
        ? "findings"
        : "clean";

  return Object.freeze({
    schemaVersion: 1,
    outcome,
    detectorCoverage: coverage,
    confirmed: confirmed.sort((a, b) => compareCandidates(a.candidate, b.candidate)),
    dismissed: dismissed.sort((a, b) => compareCandidates(a.candidate, b.candidate)),
    escalations: escalations.sort((a, b) => compareCandidates(a.candidate, b.candidate)),
    unresolved: unresolved.sort((a, b) => compareCandidates(a.candidate, b.candidate)),
  });
}

export function buildReviewPlan({ request, changes, candidates, detectorRuns, batchOptions } = {}) {
  const validatedRequest = validateReviewRequest(request);
  const coverage = detectorCoverage(detectorRuns);
  const normalizedCandidates = normalizeCandidates(candidates);
  const lineValidation = validateCandidatesOnAddedLines(normalizedCandidates, changes);
  const deduplicatedCandidates = semanticDeduplicate(lineValidation.accepted);
  const verifierBatches = planVerifierBatches(deduplicatedCandidates, batchOptions);
  return Object.freeze({
    schemaVersion: 1,
    request: validatedRequest,
    lenses: REVIEW_LENSES,
    detectorCoverage: coverage,
    rejectedCandidates: lineValidation.rejected,
    candidates: deduplicatedCandidates,
    verifierBatches,
    sideEffects: Object.freeze({ postingAuthorized: validatedRequest.postingAuthorized }),
  });
}
