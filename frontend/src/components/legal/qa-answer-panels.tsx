'use client';

import { useState } from 'react';
import {
  ChevronDown,
  ChevronRight,
  FileText,
  Loader2,
  Scale,
  ShieldCheck,
} from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from '@/components/ui/collapsible';
import { useQaRunDetail } from '@/hooks/tankstack/useQaHistory';
import type {
  QaRunStep,
  RagCitation,
  RagMessage,
  RelevantDocument,
} from '@/shared/types/qa.types';
import { RagCitationList } from './rag-citation-list';

interface QaAnswerPanelsProps {
  message: RagMessage;
  runCode?: string | null;
  onSelectCitation: (citation: RagCitation) => void;
}

type JsonObject = Record<string, unknown>;

const APPLICABILITY_LABELS: Record<string, string> = {
  APPLICABLE: 'Áp dụng',
  NOT_APPLICABLE: 'Không áp dụng',
  INDETERMINATE: 'Chưa đủ dữ kiện xác định áp dụng',
  EXCEPTED: 'Không áp dụng do ngoại lệ',
  EXCEPTION_INDETERMINATE: 'Chưa đủ dữ kiện xét ngoại lệ',
};

const COMPLIANCE_LABELS: Record<string, string> = {
  COMPLIANT: 'Đáp ứng yêu cầu',
  VIOLATED: 'Không đáp ứng yêu cầu',
  DERIVED: 'Suy diễn hệ quả pháp lý',
  INDETERMINATE: 'Chưa đủ dữ kiện kết luận',
  NOT_EVALUATED: 'Không đánh giá',
};

function isRecord(value: unknown): value is JsonObject {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function readString(source: JsonObject, ...keys: string[]): string | null {
  for (const key of keys) {
    const value = source[key];
    if (typeof value === 'string' && value.length > 0) return value;
  }
  return null;
}

function readNumber(source: JsonObject, ...keys: string[]): number | null {
  for (const key of keys) {
    const value = source[key];
    if (typeof value === 'number' && Number.isFinite(value)) return value;
  }
  return null;
}

function normalizeCitation(raw: unknown, fallbackId: number): RagCitation | null {
  if (!isRecord(raw)) return null;
  const nodeId = readString(raw, 'nodeId', 'node_id');
  const documentId = readString(raw, 'documentId', 'document_id');
  const citation = readString(raw, 'citation');
  const content = readString(raw, 'content', 'full_text', 'text');
  if (!nodeId || !documentId || !citation) return null;

  return {
    citationId: readNumber(raw, 'citationId', 'citation_id') ?? fallbackId,
    nodeId,
    documentId,
    documentName: readString(raw, 'documentName', 'document_name'),
    parentId: readString(raw, 'parentId', 'parent_id'),
    title: readString(raw, 'title'),
    citation,
    content: content ?? '',
  };
}

function toCitations(value: unknown): RagCitation[] {
  if (!Array.isArray(value)) return [];
  return value
    .map((item, index) => normalizeCitation(item, index + 1))
    .filter((item): item is RagCitation => item !== null);
}

function normalizeDocument(raw: unknown): RelevantDocument | null {
  if (!isRecord(raw)) return null;
  const documentId = readString(raw, 'documentId', 'document_id');
  if (!documentId) return null;

  return {
    documentId,
    documentName: readString(raw, 'documentName', 'document_name'),
    number: readString(raw, 'number'),
    title: readString(raw, 'title'),
    citation: readString(raw, 'citation'),
    effectiveFrom: readString(raw, 'effectiveFrom', 'effective_from'),
    status: readString(raw, 'status'),
  };
}

function toDocuments(value: unknown): RelevantDocument[] {
  if (!Array.isArray(value)) return [];
  return value
    .map((item) => normalizeDocument(item))
    .filter((item): item is RelevantDocument => item !== null);
}

function findStep(detail: { steps: QaRunStep[] } | null | undefined, stepName: string) {
  return detail?.steps.find((step) => step.stepName === stepName) ?? null;
}

function buildFallbackSummary(results: JsonObject[]): JsonObject {
  const applicability: Record<string, number> = {};
  const compliance: Record<string, number> = {};
  let pendingReview = 0;

  for (const result of results) {
    const applicabilityStatus = String(result.applicability_status ?? 'UNKNOWN');
    const complianceStatus = String(result.compliance_status ?? 'NOT_EVALUATED');
    applicability[applicabilityStatus] = (applicability[applicabilityStatus] ?? 0) + 1;
    compliance[complianceStatus] = (compliance[complianceStatus] ?? 0) + 1;
    if (result.rule_status === 'PENDING_REVIEW') pendingReview += 1;
  }

  return {
    total_rules: results.length,
    evaluated_rules: results.length,
    pending_review_rules: pendingReview,
    applicability,
    compliance,
  };
}

function readSummary(results: JsonObject[], rawSummary: unknown): JsonObject {
  if (isRecord(rawSummary)) return rawSummary;
  return buildFallbackSummary(results);
}

function SummaryChip({
  label,
  value,
}: {
  label: string;
  value: number | string;
}) {
  return (
    <span className="bg-muted/60 inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px]">
      <span className="text-muted-foreground">{label}</span>
      <span className="font-semibold">{value}</span>
    </span>
  );
}

function SummaryBlock({ summary }: { summary: JsonObject }) {
  const applicability = isRecord(summary.applicability) ? summary.applicability : {};
  const compliance = isRecord(summary.compliance) ? summary.compliance : {};
  const totalRules = readNumber(summary, 'total_rules') ?? 0;
  const evaluatedRules = readNumber(summary, 'evaluated_rules') ?? totalRules;
  const pendingReview = readNumber(summary, 'pending_review_rules') ?? 0;

  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap gap-1.5">
        <SummaryChip label="Tổng rule" value={totalRules} />
        <SummaryChip label="Đã đánh giá" value={evaluatedRules} />
        <SummaryChip label="Chờ duyệt" value={pendingReview} />
      </div>
      {Object.keys(applicability).length > 0 ? (
        <div className="flex flex-wrap gap-1.5">
          {Object.entries(applicability).map(([key, value]) => (
            <SummaryChip
              key={`applicability-${key}`}
              label={APPLICABILITY_LABELS[key] ?? key}
              value={typeof value === 'number' ? value : String(value)}
            />
          ))}
        </div>
      ) : null}
      {Object.keys(compliance).length > 0 ? (
        <div className="flex flex-wrap gap-1.5">
          {Object.entries(compliance).map(([key, value]) => (
            <SummaryChip
              key={`compliance-${key}`}
              label={COMPLIANCE_LABELS[key] ?? key}
              value={typeof value === 'number' ? value : String(value)}
            />
          ))}
        </div>
      ) : null}
    </div>
  );
}

function FactsBlock({
  factOutput,
  results,
}: {
  factOutput: JsonObject | null;
  results: JsonObject[];
}) {
  const factFacts = isRecord(factOutput?.facts) ? factOutput.facts : {};
  const evidence = isRecord(factOutput?.evidence) ? factOutput.evidence : {};
  const missingFacts = Array.isArray(factOutput?.missing_facts)
    ? factOutput.missing_facts
    : [];
  const factEntries = Object.entries(factFacts);

  const ruleMissing = results
    .flatMap((result) =>
      Array.isArray(result.missing_facts) ? result.missing_facts : [],
    )
    .filter((item): item is string => typeof item === 'string');

  const allMissing = Array.from(new Set([...missingFacts, ...ruleMissing]));

  return (
    <div className="flex flex-col gap-3">
      {factEntries.length > 0 ? (
        <div className="overflow-x-auto rounded-md border">
          <table className="w-full min-w-[420px] text-left text-xs">
            <thead className="bg-muted/50 text-muted-foreground">
              <tr>
                <th className="px-2 py-1.5 font-medium">Predicate</th>
                <th className="px-2 py-1.5 font-medium">Giá trị</th>
                <th className="px-2 py-1.5 font-medium">Bằng chứng</th>
              </tr>
            </thead>
            <tbody>
              {factEntries.map(([predicate, value]) => (
                <tr key={predicate} className="border-t align-top">
                  <td className="px-2 py-1.5 font-mono break-all">{predicate}</td>
                  <td className="px-2 py-1.5 break-all">
                    {typeof value === 'string' ? value : JSON.stringify(value)}
                  </td>
                  <td className="text-muted-foreground px-2 py-1.5 break-words">
                    {typeof evidence[predicate] === 'string'
                      ? String(evidence[predicate])
                      : '—'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="text-muted-foreground text-xs">Không có dữ kiện được trích xuất.</p>
      )}

      {allMissing.length > 0 ? (
        <div className="rounded-md border border-amber-200 bg-amber-50/60 p-2 text-xs text-amber-900">
          <p className="font-medium">Dữ kiện còn thiếu</p>
          <ul className="mt-1 list-disc space-y-0.5 pl-4">
            {allMissing.map((item, index) => (
              <li key={`${String(item)}-${index}`} className="break-all">
                {String(item)}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

function RuleResultsBlock({ results }: { results: JsonObject[] }) {
  return (
    <div className="flex flex-col gap-2">
      {results.map((result, index) => {
        const ruleId = String(result.rule_id ?? `rule-${index + 1}`);
        const applicability = String(result.applicability_status ?? 'UNKNOWN');
        const compliance = String(result.compliance_status ?? 'NOT_EVALUATED');
        const ruleStatus = String(result.rule_status ?? 'UNKNOWN');
        const missingFacts = Array.isArray(result.missing_facts)
          ? result.missing_facts.map((item) => String(item))
          : [];
        const derivedFacts = isRecord(result.derived_facts)
          ? Object.entries(result.derived_facts)
          : [];
        const explanation =
          typeof result.explanation === 'string' ? result.explanation : null;

        return (
          <div key={`${ruleId}-${index}`} className="rounded-md border p-3 text-xs">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="font-mono font-semibold break-all">{ruleId}</span>
              <Badge variant="secondary">
                {APPLICABILITY_LABELS[applicability] ?? applicability}
              </Badge>
              <Badge variant="outline">{COMPLIANCE_LABELS[compliance] ?? compliance}</Badge>
              <Badge variant="outline">{ruleStatus}</Badge>
            </div>

            {explanation ? (
              <p className="mt-2 leading-5 whitespace-pre-line">{explanation}</p>
            ) : null}

            {missingFacts.length > 0 ? (
              <p className="mt-1.5">
                <span className="text-muted-foreground">Dữ kiện thiếu: </span>
                <span className="break-all">{missingFacts.join(', ')}</span>
              </p>
            ) : null}

            {derivedFacts.length > 0 ? (
              <p className="mt-1.5">
                <span className="text-muted-foreground">Hệ quả suy diễn: </span>
                {derivedFacts
                  .map(([predicate, value]) => `${predicate} = ${String(value)}`)
                  .join('; ')}
              </p>
            ) : null}
          </div>
        );
      })}
    </div>
  );
}

/** Các panel phụ dưới câu trả lời: căn cứ pháp lý và kết quả kiểm chứng. */
export function QaAnswerPanels({
  message,
  runCode,
  onSelectCitation,
}: QaAnswerPanelsProps) {
  const metadata = message.metadata ?? {};
  const mode = typeof metadata.mode === 'string' ? metadata.mode : null;
  const metadataRunCode = typeof metadata.runCode === 'string' ? metadata.runCode : null;
  const effectiveRunCode = runCode || metadataRunCode;

  const initialLaws = toCitations(metadata.relevantLaws);
  const initialDocuments = toDocuments(metadata.relevantDocuments);

  const [legalOpen, setLegalOpen] = useState(false);
  const [verificationOpen, setVerificationOpen] = useState(false);

  const needsLegalDetail =
    legalOpen && initialLaws.length === 0 && Boolean(effectiveRunCode);
  const needsVerificationDetail =
    verificationOpen && mode === 'scenario' && Boolean(effectiveRunCode);
  const shouldLoadDetail = needsLegalDetail || needsVerificationDetail;

  const detailQuery = useQaRunDetail({
    runCode: effectiveRunCode ?? null,
    enabled: shouldLoadDetail,
  });
  const detail = detailQuery.data ?? null;

  const retrievalStep = findStep(detail, 'retrieval');
  const retrievalOutput = retrievalStep?.outputData ?? {};
  const detailLaws = toCitations(
    retrievalOutput.relevant_laws ?? retrievalOutput.relevantLaws,
  );
  const detailDocuments = toDocuments(
    retrievalOutput.relevant_documents ?? retrievalOutput.relevantDocuments,
  );

  const relevantLaws = initialLaws.length > 0 ? initialLaws : detailLaws;
  const relevantDocuments =
    initialDocuments.length > 0 ? initialDocuments : detailDocuments;
  const hasLegalData =
    initialLaws.length > 0 ||
    initialDocuments.length > 0 ||
    Boolean(effectiveRunCode);
  const showVerification = mode === 'scenario';

  const factStep = findStep(detail, 'fact_extraction');
  const verificationStep = findStep(detail, 'verification');
  const ruleRetrievalStep = findStep(detail, 'rule_retrieval');
  const verificationOutput = verificationStep?.outputData ?? null;
  const factOutput = factStep?.outputData ?? null;

  const rawResults = verificationOutput?.results;
  const hasResultsArray =
    verificationStep !== null &&
    verificationOutput !== null &&
    Object.prototype.hasOwnProperty.call(verificationOutput, 'results') &&
    Array.isArray(rawResults);
  const results = hasResultsArray
    ? (rawResults as unknown[]).filter((item): item is JsonObject => isRecord(item))
    : [];
  const summary = hasResultsArray
    ? readSummary(results, verificationOutput?.summary)
    : null;

  const missingFacts =
    factOutput && Array.isArray(factOutput.missing_facts)
      ? factOutput.missing_facts
      : [];
  const extractionFailed = factStep?.status === 'failed';
  const extractionError = factStep?.errorMessage || detail?.errorMessage || null;
  const ruleCount = readNumber(ruleRetrievalStep?.outputData ?? {}, 'rule_count');
  const ruleIds = Array.isArray(ruleRetrievalStep?.outputData?.rule_ids)
    ? (ruleRetrievalStep?.outputData?.rule_ids as unknown[])
    : null;
  const noRules = ruleRetrievalStep !== null && (ruleCount === 0 || ruleIds?.length === 0);

  let noResultMessage: string | null = null;
  let noResultError: string | null = null;
  let noResultMissing: unknown[] = [];

  if (verificationStep !== null && !hasResultsArray) {
    noResultMessage = 'Run cũ chưa lưu chi tiết kiểm chứng';
  } else if (extractionFailed || extractionError) {
    noResultMessage = 'Không thể trích xuất dữ kiện để kiểm chứng';
    noResultError = extractionError;
  } else if (Array.isArray(missingFacts) && missingFacts.length > 0) {
    noResultMessage = 'Chưa đủ dữ kiện để kiểm chứng';
    noResultMissing = missingFacts;
  } else if (noRules) {
    noResultMessage = 'Không tìm thấy quy tắc phù hợp để kiểm chứng';
  } else if (hasResultsArray && results.length === 0) {
    noResultMessage = 'Không tìm thấy quy tắc phù hợp để kiểm chứng';
  }

  return (
    <div className="flex w-full flex-col gap-2">
      {hasLegalData ? (
        <Collapsible open={legalOpen} onOpenChange={setLegalOpen}>
          <div className="bg-muted/30 rounded-lg border">
            <CollapsibleTrigger asChild>
              <button
                type="button"
                className="hover:bg-muted/50 flex w-full cursor-pointer items-center justify-between gap-2 rounded-lg px-3 py-2 text-left text-xs font-medium transition-colors"
                aria-label="Mở rộng căn cứ pháp lý"
              >
                <span className="flex items-center gap-2">
                  <Scale className="text-primary size-3.5" aria-hidden />
                  Căn cứ pháp lý
                  {relevantLaws.length > 0 || relevantDocuments.length > 0 ? (
                    <span className="text-muted-foreground font-normal">
                      ({relevantLaws.length} điều, {relevantDocuments.length} văn bản)
                    </span>
                  ) : null}
                </span>
                {legalOpen ? (
                  <ChevronDown className="text-muted-foreground size-3.5" aria-hidden />
                ) : (
                  <ChevronRight className="text-muted-foreground size-3.5" aria-hidden />
                )}
              </button>
            </CollapsibleTrigger>
            <CollapsibleContent>
              <div className="flex flex-col gap-3 border-t px-3 py-3">
                {needsLegalDetail && detailQuery.isLoading ? (
                  <p className="text-muted-foreground flex items-center gap-1.5 text-xs">
                    <Loader2 className="size-3.5 animate-spin" aria-hidden />
                    Đang tải căn cứ pháp lý...
                  </p>
                ) : needsLegalDetail && detailQuery.isError ? (
                  <p className="text-destructive text-xs">
                    Không thể tải căn cứ pháp lý từ run.
                  </p>
                ) : (
                  <>
                    {relevantLaws.length > 0 ? (
                      <RagCitationList
                        citations={relevantLaws}
                        onSelect={onSelectCitation}
                      />
                    ) : null}
                    {relevantDocuments.length > 0 ? (
                      <div className="flex flex-col gap-1.5">
                        <p className="text-muted-foreground flex items-center gap-1.5 text-[11px] font-semibold tracking-wide uppercase">
                          <FileText className="size-3.5" aria-hidden />
                          Văn bản liên quan
                        </p>
                        <ul className="flex flex-col gap-1.5">
                          {relevantDocuments.map((document) => (
                            <li
                              key={document.documentId}
                              className="rounded-md border bg-card px-2.5 py-2 text-xs"
                            >
                              <p className="font-medium">
                                {document.documentName || document.documentId}
                              </p>
                              <p className="text-muted-foreground mt-0.5 text-[11px]">
                                {[document.number, document.title, document.status]
                                  .filter(Boolean)
                                  .join(' · ') || document.documentId}
                              </p>
                            </li>
                          ))}
                        </ul>
                      </div>
                    ) : null}
                    {relevantLaws.length === 0 && relevantDocuments.length === 0 ? (
                      <p className="text-muted-foreground text-xs">
                        Không có căn cứ pháp lý được truy xuất.
                      </p>
                    ) : null}
                  </>
                )}
              </div>
            </CollapsibleContent>
          </div>
        </Collapsible>
      ) : null}

      {showVerification ? (
        <Collapsible open={verificationOpen} onOpenChange={setVerificationOpen}>
          <div className="bg-muted/30 rounded-lg border">
            <CollapsibleTrigger asChild>
              <button
                type="button"
                className="hover:bg-muted/50 flex w-full cursor-pointer items-center justify-between gap-2 rounded-lg px-3 py-2 text-left text-xs font-medium transition-colors"
                aria-label="Mở rộng kết quả kiểm chứng"
              >
                <span className="flex items-center gap-2">
                  <ShieldCheck className="text-primary size-3.5" aria-hidden />
                  Kết quả kiểm chứng
                  <span className="text-muted-foreground font-normal">— bấm để xem</span>
                </span>
                {verificationOpen ? (
                  <ChevronDown className="text-muted-foreground size-3.5" aria-hidden />
                ) : (
                  <ChevronRight className="text-muted-foreground size-3.5" aria-hidden />
                )}
              </button>
            </CollapsibleTrigger>
            <CollapsibleContent>
              <div className="flex flex-col gap-3 border-t px-3 py-3 text-xs">
                {!effectiveRunCode ? (
                  <p className="text-muted-foreground">
                    Chưa tìm thấy thông tin run cho câu trả lời này.
                  </p>
                ) : detailQuery.isLoading ? (
                  <p className="text-muted-foreground flex items-center gap-1.5">
                    <Loader2 className="size-3.5 animate-spin" aria-hidden />
                    Đang tải kết quả kiểm chứng...
                  </p>
                ) : detailQuery.isError ? (
                  <p className="text-destructive">Không thể tải chi tiết kiểm chứng.</p>
                ) : hasResultsArray && results.length > 0 && summary ? (
                  <>
                    <SummaryBlock summary={summary} />
                    <FactsBlock factOutput={factOutput} results={results} />
                    <div className="flex flex-col gap-2">
                      <p className="text-muted-foreground text-[11px] font-semibold tracking-wide uppercase">
                        Kết quả theo quy tắc
                      </p>
                      <RuleResultsBlock results={results} />
                    </div>
                    <details className="rounded-md border bg-card p-2">
                      <summary className="text-muted-foreground cursor-pointer text-[11px] font-medium">
                        Raw JSON
                      </summary>
                      <pre className="mt-2 max-h-64 overflow-auto text-[11px] break-all whitespace-pre-wrap">
                        {JSON.stringify(
                          {
                            factExtraction: factOutput,
                            verification: verificationOutput,
                          },
                          null,
                          2,
                        )}
                      </pre>
                    </details>
                  </>
                ) : (
                  <div className="flex flex-col gap-1.5">
                    <p className="text-muted-foreground">
                      {noResultMessage ?? 'Không có kết quả kiểm chứng.'}
                    </p>
                    {noResultError ? (
                      <p className="text-destructive break-words">{noResultError}</p>
                    ) : null}
                    {noResultMissing.length > 0 ? (
                      <ul className="list-disc space-y-0.5 pl-4">
                        {noResultMissing.map((item, index) => (
                          <li key={`${String(item)}-${index}`} className="break-all">
                            {String(item)}
                          </li>
                        ))}
                      </ul>
                    ) : null}
                  </div>
                )}
              </div>
            </CollapsibleContent>
          </div>
        </Collapsible>
      ) : null}
    </div>
  );
}
