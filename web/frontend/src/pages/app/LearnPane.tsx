import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  checkLearnLesson,
  completeLearnLesson,
  createAgentSkill,
  listLearnLessons,
  loadLearnProgress,
  type LearnLesson,
} from "../../api";
import { useLang } from "../../i18n";

export function LearnPane({ apiKey }: { apiKey: string }) {
  const { lang, t } = useLang();
  const [lessons, setLessons] = useState<LearnLesson[]>([]);
  const [done, setDone] = useState<Record<string, boolean>>({});
  const [openId, setOpenId] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [skillBody, setSkillBody] = useState("");

  const load = () => {
    Promise.all([listLearnLessons(apiKey), loadLearnProgress(apiKey)])
      .then(([rows, progress]) => {
        setLessons(rows);
        const next: Record<string, boolean> = {};
        for (const [id, row] of Object.entries(progress.lessons || {})) next[id] = Boolean(row.completed);
        setDone(next);
        if (!openId && rows[0]) setOpenId(rows[0].id);
      })
      .catch((err: unknown) => setError(err instanceof Error ? err.message : t("learn.loadError")));
  };

  useEffect(() => {
    load();
  }, [apiKey]);

  const current = lessons.find((row) => row.id === openId) || lessons[0];

  const runCheck = () => {
    if (!current) return;
    setError(null);
    checkLearnLesson(apiKey, current.id)
      .then((result) => setNotice(result.passed ? t("learn.passed") : result.fix || t("learn.failed")))
      .catch((err: unknown) => setError(err instanceof Error ? err.message : t("learn.loadError")));
  };

  const finish = () => {
    if (!current) return;
    setError(null);
    completeLearnLesson(apiKey, current.id)
      .then(() => {
        setNotice(t("learn.kept"));
        load();
      })
      .catch((err: unknown) => setError(err instanceof Error ? err.message : t("learn.failed")));
  };

  const saveSkill = () => {
    const body = skillBody.trim();
    if (!body) return;
    createAgentSkill({ name: "Học trả lời khách", body, tags: ["learn"], description: "Learn AI" }, apiKey)
      .then(() => setNotice(t("learn.skillSaved")))
      .catch((err: unknown) => setError(err instanceof Error ? err.message : t("learn.loadError")));
  };

  if (!lessons.length && !error) return <p className="app-muted">{t("learn.loading")}</p>;

  return (
    <div className="app-panel">
      <div className="app-panel-inner">
        <h2>{t("learn.title")}</h2>
        <p className="app-muted">{t("learn.lead")}</p>
        {error && <p className="app-error-inline" role="alert">{error}</p>}
        {notice && <p role="status">{notice}</p>}
        <ol>
          {lessons.map((lesson) => (
            <li key={lesson.id}>
              <button type="button" className="app-card-action" onClick={() => { setOpenId(lesson.id); setNotice(null); }}>
                {lang === "en" ? lesson.titleEn || lesson.title : lesson.title}
              </button>
              {done[lesson.id] ? <span> {t("learn.done")}</span> : null}
            </li>
          ))}
        </ol>
        {current && (
          <section>
            <h3>{lang === "en" ? current.titleEn || current.title : current.title}</h3>
            <p>{current.steps.example}</p>
            <p>{current.steps.practice}</p>
            <p>
              <strong>{current.practice.sampleLabel}</strong>: {current.practice.sample}
            </p>
            {current.practice.screen ? <p><Link to={current.practice.screen}>{t("learn.openScreen")}</Link></p> : null}
            {current.id === "keep-skill" && (
              <form className="app-form" onSubmit={(event) => { event.preventDefault(); saveSkill(); }}>
                <label>
                  {t("learn.skillBody")}
                  <textarea value={skillBody} onChange={(event) => setSkillBody(event.target.value)} rows={3} />
                </label>
                <button type="submit" className="app-card-action">{t("learn.saveSkill")}</button>
              </form>
            )}
            <p>{current.steps.check}</p>
            <p>{current.steps.keep}</p>
            <button type="button" className="app-card-action" onClick={runCheck}>{t("learn.check")}</button>
            <button type="button" className="app-card-action" onClick={finish}>{t("learn.complete")}</button>
          </section>
        )}
      </div>
    </div>
  );
}
