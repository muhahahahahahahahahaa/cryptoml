"use client";
import { useEffect, useState } from "react";
import { Badge, Panel, Fields, Grid, useSymbol } from "./ui";
import { useUI, useStatus } from "./lib/store";
import { envelope } from "./lib/core";

type Check = { status: string; reasons: string[]; estimated_ms: number | null };
type Model = Check & {
  columns: number;
  age_days: number;
  calibration_ready: boolean;
  feature_ready: boolean;
  gated_inputs: string[];
  absent: string[];
  below_minimum: string[];
  nulls: string[];
  freshness: string;
  last_prediction: number | null;
};
type Entry = Check & {
  days_remaining: number | null;
  threshold_ready: boolean;
  cut: number | null;
  model: string;
};
type Audit = {
  as_of: number;
  scores: {
    count: number;
    required: number;
    prior_days: number;
    invalid: number;
  };
  symbols: Record<
    string,
    {
      market: string;
      last_feature_close: number | null;
      quote_age_ms: number | null;
      models: Record<string, Model>;
      entries: Record<string, Entry>;
      frames: Record<
        string,
        { remaining: number; percent: number; estimate: number }
      >;
    }
  >;
  dependencies: {
    feature: string;
    M0: boolean;
    M3: boolean;
    source: string;
    min_bars: number;
    confirmation_bars: number;
    parents: string;
    initialization: string;
  }[];
};
const time = (v: number | null) =>
  v ? new Date(v).toISOString().slice(0, 16).replace("T", " ") + " UTC" : "—";
export default function AuditPanel() {
  const { p, n } = useUI(),
    s = useSymbol(),
    status = useStatus();
  const [data, save] = useState<Audit>(),
    [problem, fail] = useState(false),
    [model, select] = useState<"M0" | "M3">("M0"),
    [gates, toggle] = useState(true);
  const tr = (en: string, mn: string) => (p.lang === "mn" ? mn : en);
  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function update() {
      try {
        const resp = await fetch("/api/paper/health", {
          cache: "no-store",
          signal: AbortSignal.any([
            controller.signal,
            AbortSignal.timeout(9000),
          ]),
        });
        if (!resp.ok) throw Error();
        const value = (envelope(await resp.json()) as { readiness?: Audit })
          .readiness;
        if (
          !value?.symbols ||
          !Array.isArray(value.dependencies) ||
          !value.scores
        )
          throw Error();
        if (!controller.signal.aborted) {
          save(value);
          fail(false);
        }
      } catch {
        if (!controller.signal.aborted) fail(true);
      }
      if (!controller.signal.aborted) timer = setTimeout(update, 15000);
    }
    void update();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, []);
  const x = data?.symbols[s];
  const title = tr("Readiness audit", "Бэлэн байдлын аудит");
  if (!data || !x || problem)
    return (
      <Panel
        title={title}
        action={<Badge v={problem ? "BLOCKED" : "WARMING_UP"} />}
      >
        <p>
          {problem
            ? tr(
                "Readiness details unavailable. Check the updated read-only API.",
                "Аудитын мэдээлэл ирсэнгүй. Шинэчилсэн API-г шалгана уу.",
              )
            : tr("Loading evidence…", "Мэдээлэл уншиж байна…")}
        </p>
      </Panel>
    );
  const checked = x.models[model];
  const badge = (v: string) =>
    status === "DISCONNECTED"
      ? "DISCONNECTED"
      : status === "STALE"
        ? "DATA_STALE"
        : v;
  const yn = (v: boolean) => (v ? tr("Yes", "Тийм") : tr("No", "Үгүй"));
  return (
    <div className="stack" data-testid="readiness">
      <Panel title={title + " · " + s} action={<Badge v={badge(x.market)} />}>
        <p>
          {tr("Quote age", "Ханшийн нас")}{" "}
          {x.quote_age_ms == null ? "—" : n(x.quote_age_ms / 1000) + "s"} ·{" "}
          {tr("Last feature close", "Шинжийн сүүлчийн хаалт")}{" "}
          {time(x.last_feature_close)} · {tr("Audit snapshot", "Шалгасан цаг")}{" "}
          {time(data.as_of)}
        </p>
        <p>
          {tr(
            "Estimates assume continuous fresh bars. 503 is a shared safety gate. No individual feature has an exact 503-bar minimum. Published thresholds and live accounts are unchanged.",
            "Тооцоолсон хугацаа нь тасралтгүй шинэ лаа ирэх нөхцөлтэй. 503 нь нийтлэг хамгаалалтын босго. Яг 503 бар шаардах ганц шинж байхгүй. Данс болон босгыг өөрчлөөгүй.",
          )}
        </p>
        <Grid
          head={[
            tr("Frame", "Хугацаа"),
            tr("Progress", "Явц"),
            tr("Bars left", "Үлдсэн бар"),
            tr("Earliest estimate", "Боломжит хугацаа"),
          ]}
          rows={Object.entries(x.frames).map(([tf, v]) => [
            tf,
            n(v.percent) + "%",
            v.remaining,
            v.remaining ? time(v.estimate) : tr("Complete", "Бүрдсэн"),
          ])}
        />
      </Panel>
      <div className="two">
        {Object.entries(x.models).map(([k, m]) => (
          <Panel
            key={k}
            title={k + " · " + m.columns}
            action={<Badge v={badge(m.status)} />}
          >
            <Fields
              rows={[
                [tr("Age", "Нас"), m.age_days + tr(" days", " хоног")],
                [tr("Artifact", "Загвар"), <Badge key="age" v={m.freshness} />],
                [tr("Restriction", "Хязгаарлалт"), "SHADOW_ONLY"],
                [tr("Features", "Шинжүүд"), yn(m.feature_ready)],
                [tr("Calibration", "Калибровк"), yn(m.calibration_ready)],
                [
                  tr("Last prediction", "Сүүлчийн таамаглал"),
                  time(m.last_prediction),
                ],
                [
                  tr("Absent / native null", "Байхгүй / хоосон"),
                  m.absent.length + " / " + m.nulls.length,
                ],
                [tr("Reasons", "Шалтгаан"), m.reasons.join(" · ") || "—"],
              ]}
            />
          </Panel>
        ))}
        {Object.entries(x.entries).map(([k, v]) => (
          <Panel
            key={k}
            title={k + " · " + v.model}
            action={<Badge v={badge(v.status)} />}
          >
            <Fields
              rows={[
                [tr("Threshold ready", "Босго бэлэн"), yn(v.threshold_ready)],
                [tr("Cutoff", "Босго"), n(v.cut, 6)],
                [
                  tr("Earliest estimate", "Боломжит хугацаа"),
                  time(v.estimated_ms),
                ],
                [tr("Days remaining", "Үлдсэн хоног"), n(v.days_remaining)],
                [tr("Reasons", "Шалтгаан"), v.reasons.join(" · ") || "—"],
              ]}
            />
            {k === "E3" && (
              <p>
                {tr(
                  "Pooled scores from 30 previous UTC days",
                  "Өмнөх 30 UTC хоногийн нийлсэн оноо",
                )}{" "}
                · {data.scores.count} / {data.scores.required}{" "}
                <progress
                  value={Math.min(data.scores.count, data.scores.required)}
                  max={data.scores.required}
                />
              </p>
            )}
          </Panel>
        ))}
      </div>
      <Panel
        title={tr("Feature dependencies", "Шинжүүдийн хамаарал")}
        action={
          <select
            aria-label="Readiness model"
            value={model}
            onChange={(e) => select(e.target.value as "M0" | "M3")}
          >
            <option>M0</option>
            <option>M3</option>
          </select>
        }
      >
        <p>
          {tr("Below mathematical minimum", "Доод хязгаарт хүрээгүй")} ·{" "}
          {checked.below_minimum.join(", ") || "0"} ·{" "}
          {tr("Affected by shared gate", "Нийтлэг босгонд хамаарах")} ·{" "}
          {checked.gated_inputs.length}
        </p>
        <p>
          {tr("Missing columns", "Дутуу багана")} ·{" "}
          {checked.absent.join(", ") || "0"} ·{" "}
          {tr(
            "A native null can be valid. The minimum is not proof of convergence.",
            "Хоосон утга зөвшөөрөгдөж болно. Доод хязгаар нь утга тогтворжсоны баталгаа биш.",
          )}
        </p>
        <div className="toolbar">
          <label>
            <input
              type="checkbox"
              checked={gates}
              onChange={(e) => toggle(e.target.checked)}
            />
            {tr(
              "Only blocked or gated inputs",
              "Зөвхөн босго болон сааталтай оролтууд",
            )}
          </label>
        </div>
        <Grid
          head={[
            tr("Feature", "Шинж"),
            tr("Source", "Эх үүсвэр"),
            tr("Min bars", "Доод бар"),
            tr("Confirmation", "Баталгаажих бар"),
            tr("State", "Төлөв"),
            tr("Parents", "Хамаарал"),
          ]}
          rows={data.dependencies
            .filter(
              (d) =>
                d[model] &&
                (!gates ||
                  [
                    ...checked.gated_inputs,
                    ...checked.absent,
                    ...checked.below_minimum,
                  ].includes(d.feature)),
            )
            .map((d) => [
              d.feature,
              d.source,
              d.min_bars,
              d.confirmation_bars,
              checked.absent.includes(d.feature)
                ? "BLOCKED"
                : checked.below_minimum.includes(d.feature)
                  ? "INSUFFICIENT_HISTORY"
                  : checked.gated_inputs.includes(d.feature)
                    ? "WARMING_UP"
                    : checked.nulls.includes(d.feature)
                      ? "NaN"
                      : "—",
              <span key="p" title={d.initialization}>
                {d.parents}
              </span>,
            ])}
          empty={tr("No gated inputs", "Босгоор хаасан оролт алга")}
        />
      </Panel>
    </div>
  );
}
