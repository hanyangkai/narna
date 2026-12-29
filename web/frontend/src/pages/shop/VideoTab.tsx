import { useEffect, useRef, useState } from "react";
import { api, API_BASE, type ShopSummary } from "./shopApi";
import { errMsg, Notice, t, useAsync, type Lang } from "./ui";
import { isVideoFile, takeHandedVideos, uploadVideo, type VideoChannel, type VideoEdit, type VideoFile, type VideoState } from "./videoApi";

const STEPS: Record<string, [string, string]> = {
  "": ["Đang chờ tới lượt", "Waiting in line"],
  listen: ["Đang nghe lời nói trong video", "Listening to the speech"],
  plan: ["Đang lên kế hoạch cắt", "Planning the cut"],
  cut: ["Đang cắt ghép", "Cutting and joining"],
  export: ["Đang chèn chữ và xuất video", "Adding text and exporting"],
};

const mb = (bytes: number) => `${Math.round(bytes / 1024 / 1024)} MB`;

export default function VideoTab({ shop, goto, lang }: { shop: ShopSummary; goto: (tab: string) => void; lang: Lang }) {
  const state = useAsync<VideoState>(() => api(`/shops/${shop.id}/videos`), [shop.id]);
  const [picked, setPicked] = useState<VideoFile[]>([]);
  const [uploading, setUploading] = useState<{ name: string; fraction: number } | null>(null);
  const [request, setRequest] = useState("");
  const [skill, setSkill] = useState("");
  const [target, setTarget] = useState<number | null>(null); // the edit being revised
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);
  const input = useRef<HTMLTextAreaElement>(null);
  const end = useRef<HTMLDivElement>(null);
  const data = state.data;
  const edits = data?.edits ?? [];
  const working = edits.some((e) => e.status === "queued" || e.status === "running");

  const addFiles = async (files: File[]) => {
    setError("");
    for (const file of files) {
      if (!isVideoFile(file)) {
        setError(t(lang, `${file.name} không phải video.`, `${file.name} is not a video.`));
        continue;
      }
      try {
        setUploading({ name: file.name, fraction: 0 });
        const video = await uploadVideo(shop.id, file, (fraction) => setUploading({ name: file.name, fraction }));
        setPicked((prev) => [...prev, video]);
        setTarget(null);
      } catch (e) {
        setError(`${file.name}: ${errMsg(e)}`);
      }
    }
    setUploading(null);
    state.reload();
  };

  useEffect(() => {
    const handed = takeHandedVideos();
    if (!handed) return;
    setRequest(handed.request);
    void addFiles(handed.files);
    // Only on arrival from the main chat.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const reload = state.reload;
  useEffect(() => {
    if (!working) return;
    const timer = setInterval(reload, 4000);
    return () => clearInterval(timer);
  }, [working, reload]);

  useEffect(() => {
    end.current?.scrollIntoView({ block: "nearest" });
  }, [edits.length, working]);

  const send = async () => {
    if (sending || uploading) return;
    // With no clip picked, a message changes the newest video.
    const parent = target ?? (picked.length ? null : [...edits].reverse().find((e) => e.status === "done")?.id ?? null);
    if (!picked.length && !parent) {
      setError(t(lang, "Hãy tải video lên trước.", "Upload a video first."));
      return;
    }
    if (!request.trim() && !skill) {
      setError(t(lang, "Hãy ghi yêu cầu hoặc chọn kiểu video.", "Write a request or choose a style."));
      return;
    }
    setSending(true);
    setError("");
    try {
      await api(`/shops/${shop.id}/videos/edits`, { method: "POST", json: { request, skill, asset_ids: picked.map((v) => v.id), parent_id: parent } });
      setRequest("");
      setSkill("");
      setPicked([]);
      setTarget(null);
      state.reload();
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setSending(false);
    }
  };

  const remove = async (video: VideoFile) => {
    if (!window.confirm(t(lang, `Xóa ${video.name}?`, `Delete ${video.name}?`))) return;
    try {
      await api(`/shops/${shop.id}/videos/files/${video.id}`, { method: "DELETE" });
      setPicked((prev) => prev.filter((v) => v.id !== video.id));
      state.reload();
    } catch (e) {
      setError(errMsg(e));
    }
  };

  const spare = (data?.uploads ?? []).filter((v) => !picked.some((p) => p.id === v.id));

  return (
    <div
      className="shop-video"
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => {
        e.preventDefault();
        void addFiles([...e.dataTransfer.files]);
      }}
    >
      {state.error && <Notice kind="error">{state.error}</Notice>}
      {data && !edits.length && (
        <div className="shop-video-empty">
          <h3>{t(lang, "Gửi video, nói muốn cắt thế nào", "Send a video and say how to cut it")}</h3>
          <p className="shop-muted">
            {t(lang, "NARNA cắt, ghép, bỏ khoảng lặng, thêm phụ đề, chèn chữ và giá. Xem thử xong anh/chị mới đăng.", "NARNA cuts, joins, removes silence, adds subtitles, text and prices. You preview before anything is posted.")}
          </p>
        </div>
      )}
      {edits.map((e) => (
        <EditTurn key={e.id} edit={e} shop={shop} lang={lang} channels={data?.channels ?? []} goto={goto}
          onRevise={() => { setTarget(e.id); setPicked([]); input.current?.focus(); }} onDelete={remove} />
      ))}
      <div ref={end} />

      <div className="shop-video-composer">
        {error && <Notice kind="error" onClose={() => setError("")}>{error}</Notice>}
        {target && (
          <p className="shop-muted">
            {t(lang, `Đang sửa video số ${target}.`, `Changing video ${target}.`)}{" "}
            <button type="button" className="shop-link" onClick={() => setTarget(null)}>{t(lang, "Bỏ", "Cancel")}</button>
          </p>
        )}
        {(picked.length > 0 || uploading) && (
          <ul className="shop-video-picked">
            {picked.map((v, i) => (
              <li key={v.id}>
                {i + 1}. {v.name} ({Math.round(v.duration)}s)
                <button type="button" className="shop-x" aria-label={t(lang, `Bỏ ${v.name}`, `Remove ${v.name}`)} onClick={() => setPicked(picked.filter((p) => p.id !== v.id))}>✕</button>
              </li>
            ))}
            {uploading && (
              <li>
                {uploading.name} <progress value={uploading.fraction} max={1} aria-label={t(lang, "Đang tải lên", "Uploading")} /> {Math.round(uploading.fraction * 100)}%
              </li>
            )}
          </ul>
        )}
        <div className="shop-video-skills" role="group" aria-label={t(lang, "Kiểu video", "Video style")}>
          {(data?.skills ?? []).map((s) => (
            <button key={s.key} type="button" aria-pressed={skill === s.key} className={skill === s.key ? "is-on" : ""} onClick={() => setSkill(skill === s.key ? "" : s.key)}>
              {lang === "en" ? s.name_en : s.name}
            </button>
          ))}
        </div>
        <textarea
          ref={input}
          rows={2}
          value={request}
          aria-label={t(lang, "Yêu cầu cắt ghép", "Edit request")}
          placeholder={edits.length && !picked.length
            ? t(lang, "Muốn sửa gì? Ví dụ: ngắn lại còn 15 giây, bỏ phụ đề", "What should change? For example: shorten to 15 seconds, no subtitles")
            : t(lang, "Ví dụ: ghép 2 clip, bỏ đoạn im lặng, còn 30 giây, ghi giá 159k", "For example: join both clips, remove silence, 30 seconds, show the price 159k")}
          onChange={(e) => setRequest(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              void send();
            }
          }}
        />
        <div className="shop-video-actions">
          <label className="btn btn-secondary">
            {t(lang, "Tải video lên", "Upload video")}
            <input type="file" accept="video/*" multiple disabled={!!uploading} onChange={(e) => { const files = [...(e.target.files ?? [])]; e.target.value = ""; void addFiles(files); }} />
          </label>
          {spare.length > 0 && (
            <select value="" aria-label={t(lang, "Dùng lại video đã tải", "Reuse an uploaded video")} onChange={(e) => {
              const video = spare.find((v) => v.id === Number(e.target.value));
              if (video) { setPicked([...picked, video]); setTarget(null); }
            }}>
              <option value="">{t(lang, "Dùng lại video đã tải", "Reuse an uploaded video")}</option>
              {spare.map((v) => <option key={v.id} value={v.id}>{v.name} ({Math.round(v.duration)}s)</option>)}
            </select>
          )}
          <button type="button" className="btn btn-primary" disabled={sending || !!uploading || !data} onClick={() => void send()}>
            {t(lang, "Gửi", "Send")}
          </button>
        </div>
        {data && (
          <p className="shop-muted">
            {t(lang,
              `Tháng này đã dùng ${data.usage.edits_used}/${data.usage.edits_limit} lượt dựng. Mỗi tệp tối đa ${mb(data.usage.max_file_bytes)}. Video gốc giữ ${data.keep_days.upload} ngày, video đã dựng giữ ${data.keep_days.output} ngày.`,
              `${data.usage.edits_used} of ${data.usage.edits_limit} edits used this month. Up to ${mb(data.usage.max_file_bytes)} per file. Originals are kept ${data.keep_days.upload} days, finished videos ${data.keep_days.output} days.`)}
          </p>
        )}
      </div>
    </div>
  );
}

function EditTurn({ edit, shop, lang, channels, goto, onRevise, onDelete }: {
  edit: VideoEdit; shop: ShopSummary; lang: Lang; channels: VideoChannel[]; goto: (tab: string) => void; onRevise: () => void; onDelete: (video: VideoFile) => void;
}) {
  const [posting, setPosting] = useState(false);
  // Links are re-signed on every refresh; keep the first one so the player does not restart.
  const url = useRef("");
  if (edit.output && !url.current) url.current = API_BASE + edit.output.url;
  const waiting = edit.status === "queued" || edit.status === "running";
  const step = STEPS[edit.step] ?? STEPS[""];
  return (
    <article className="shop-video-turn">
      <p className="shop-video-request">{edit.request || t(lang, "Dựng theo kiểu đã chọn", "Use the chosen style")}</p>
      {waiting && <p role="status" className="shop-video-status">{t(lang, step[0], step[1])}…</p>}
      {edit.status === "failed" && <Notice kind="error">{edit.error}</Notice>}
      {edit.reply && <p>{edit.reply}</p>}
      {edit.warnings.map((w) => <p key={w} className="shop-muted">{w}</p>)}
      {edit.output && (
        <>
          <video src={url.current} controls playsInline preload="metadata" />
          <div className="shop-video-actions">
            <button type="button" className="btn btn-primary" onClick={() => setPosting(!posting)}>{t(lang, "Đăng lên kênh", "Post to a channel")}</button>
            <button type="button" className="btn btn-secondary" onClick={onRevise}>{t(lang, "Sửa thêm", "Change it")}</button>
            <a className="btn btn-secondary" href={`${url.current}?download=1`}>{t(lang, "Tải về", "Download")}</a>
            <button type="button" className="shop-link" onClick={() => onDelete(edit.output!)}>{t(lang, "Xóa", "Delete")}</button>
          </div>
          {posting && <PublishForm edit={edit} shop={shop} lang={lang} channels={channels} goto={goto} />}
        </>
      )}
      {edit.status === "done" && !edit.output && <p className="shop-muted">{t(lang, "Video này đã bị xóa.", "This video was deleted.")}</p>}
    </article>
  );
}

function PublishForm({ edit, shop, lang, channels, goto }: { edit: VideoEdit; shop: ShopSummary; lang: Lang; channels: VideoChannel[]; goto: (tab: string) => void }) {
  const [where, setWhere] = useState(0);
  const [text, setText] = useState("");
  const [post, setPost] = useState<{ id: number; status: string; permalink?: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const tries = useRef(0);

  useEffect(() => {
    if (post?.status !== "processing" || tries.current >= 30) return;
    const timer = setTimeout(() => {
      tries.current += 1;
      api<{ post: typeof post }>(`/shops/${shop.id}/channels/posts/${post.id}/refresh`, { method: "POST" })
        .then((r) => setPost(r.post))
        .catch((e) => { setError(errMsg(e)); setPost(null); });
    }, 8000);
    return () => clearTimeout(timer);
  }, [post, shop.id]);

  if (!channels.length) {
    return (
      <p className="shop-muted">
        {t(lang, "Chưa kết nối Facebook hoặc Instagram.", "Facebook or Instagram is not connected.")}{" "}
        <button type="button" className="shop-link" onClick={() => goto("channels")}>{t(lang, "Kết nối kênh", "Connect a channel")}</button>
      </p>
    );
  }
  if (post?.status === "published") {
    return <Notice kind="ok">{t(lang, "Đã đăng.", "Posted.")} {post.permalink && <a href={post.permalink} target="_blank" rel="noreferrer">{t(lang, "Xem bài", "Open the post")}</a>}</Notice>;
  }
  if (post) return <Notice kind="info">{t(lang, "Kênh đã nhận video và đang xử lý.", "The channel has the video and is processing it.")}</Notice>;
  return (
    <div className="shop-video-publish">
      {error && <Notice kind="error">{error}</Notice>}
      <select value={where} aria-label={t(lang, "Kênh đăng", "Channel")} onChange={(e) => setWhere(Number(e.target.value))}>
        {channels.map((c, i) => <option key={`${c.channel}-${c.account_id}`} value={i}>{c.title}: {c.name || c.account_id}</option>)}
      </select>
      <textarea rows={3} value={text} aria-label={t(lang, "Nội dung bài đăng", "Post text")} placeholder={t(lang, "Nội dung bài đăng", "Post text")} onChange={(e) => setText(e.target.value)} />
      <button type="button" className="btn btn-primary" disabled={busy} onClick={async () => {
        setBusy(true);
        setError("");
        try {
          const c = channels[where];
          tries.current = 0;
          setPost((await api(`/shops/${shop.id}/videos/edits/${edit.id}/publish`, { method: "POST", json: { channel: c.channel, account_id: c.account_id, text } })).post);
        } catch (e) {
          setError(errMsg(e));
        } finally {
          setBusy(false);
        }
      }}>{busy ? t(lang, "Đang gửi…", "Sending…") : t(lang, "Đăng ngay", "Post now")}</button>
    </div>
  );
}
