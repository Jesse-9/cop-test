import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { RunMeta, RunRecording } from "../api/types";
import { Badge, EmptyState, InlineError, LoadingState, SectionTitle } from "../components/ui";
import { formatTime, ORDER_STATUS_LABELS, orderStatusTone } from "../domain/status";

export function RunsPage() {
  const [runs, setRuns] = useState<RunMeta[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [videosOnly, setVideosOnly] = useState(false);
  const load = useCallback(async () => {
    setError("");
    try {
      setRuns((await api.listRuns()).runs);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => {
    void load();
    const timer = window.setInterval(() => void load(), 10_000);
    return () => window.clearInterval(timer);
  }, [load]);
  const needle = query.trim().toLowerCase();
  const filtered = runs.filter((run) => {
    const video = run.result?.recording as RunRecording | undefined;
    if (videosOnly && video?.status !== "ok" && video?.status !== "partial") return false;
    return !needle || [run.order_id, run.run_id, run.variant_id, run.status,
      ORDER_STATUS_LABELS[run.status], ...(run.template_ids ?? [])]
      .join(" ").toLowerCase().includes(needle);
  });
  return (
    <div className="page">
      <SectionTitle title="运行记录" description="查看工序组合、仿真结果与录像；每 10 秒自动刷新最近 200 条记录。"
        actions={<button className="button button-secondary" onClick={() => void load()}>刷新记录</button>} />
      <div className="toolbar">
        <label className="field field-compact">
          <span className="field-label">搜索运行</span>
          <input type="search" value={query} placeholder="订单、方案、工序、状态…" onChange={(event) => setQuery(event.target.value)} />
        </label>
        <label><input type="checkbox" checked={videosOnly} onChange={(event) => setVideosOnly(event.target.checked)} /> 仅显示有录像的运行</label>
        <span className="muted toolbar-count">{filtered.length} / {runs.length} 条记录</span>
      </div>
      {error ? <InlineError message={error} onRetry={() => void load()} /> : null}
      {loading ? <LoadingState label="加载运行记录…" /> : null}
      {!loading && !error && !filtered.length ? <EmptyState title="没有匹配的运行记录" description="启动订单时勾选录制本次运行，结束后可在这里打开录像。" /> : null}
      {filtered.length ? <div className="table-wrap"><table className="data-table">
        <thead><tr><th>订单 / 方案</th><th>工序组合</th><th>运行状态</th><th>开始时间</th><th>录像</th><th>运行记录</th></tr></thead>
        <tbody>{filtered.map((run) => {
          const video = run.result?.recording as RunRecording | undefined;
          const playable = video?.status === "ok" || video?.status === "partial";
          return <tr key={run.run_id}>
            <td><Link to={`/orders/${encodeURIComponent(run.order_id)}`}>{run.order_id}</Link><span className="mono cell-sub">{run.variant_id || `v${run.order_version}`}</span></td>
            <td>{(run.template_ids ?? []).join(" · ") || "未记录"}{run.target ? <span className="muted cell-sub">{run.target.item_type} × {run.target.quantity}</span> : null}</td>
            <td><Badge tone={orderStatusTone(run.status)}>{ORDER_STATUS_LABELS[run.status]}</Badge>{run.stop_reason ? <span className="muted cell-sub">{run.stop_reason}</span> : null}</td>
            <td>{formatTime(run.started_at)}</td>
            <td>{playable ? <><Link to={`/runs/${encodeURIComponent(run.run_id)}#recording`}>播放录像</Link><span className="muted cell-sub">{video.video_seconds?.toFixed(1) ?? "—"} s{video.status === "partial" ? " · 部分录像" : ""}</span></> : video?.status === "failed" ? "录制失败" : !run.finished_at ? "运行中" : "未录制"}</td>
            <td><Link to={`/runs/${encodeURIComponent(run.run_id)}`}>查看详情</Link></td>
          </tr>;
        })}</tbody>
      </table></div> : null}
    </div>
  );
}
