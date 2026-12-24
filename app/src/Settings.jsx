import React, { useEffect, useRef, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import {
  Check,
  CircleCheck,
  Download,
  FolderCog,
  FolderOpen,
  Languages,
  Library,
  Youtube as YoutubeIcon,
  LoaderCircle,
  Plus,
  SlidersHorizontal,
  Settings,
  Video,
  Trash2,
  X,
} from "lucide-react";
import { useLanguage, useT } from "./i18n";
import { call } from "./studio";
import designs from "../../engine/designs.json";
import readme from "../../README.md?raw";

// Keep the setup guide available inside the desktop webview, even offline.
const youtubeGuide = readme.split("## YouTube\n")[1]?.split("\n## ")[0].trim();

export function downloadPercent(models) {
  const size = models.reduce(
    (sum, m) => sum + (m.total || m.sizeBytes || 0),
    0,
  );
  const bytes = models.reduce((sum, m) => sum + m.bytes, 0);
  return size ? Math.min(100, Math.floor((100 * bytes) / size)) : 0;
}

export function useSettings(notify) {
  const { lang, setLang, t } = useLanguage();
  const [section, open] = useState(null);
  const [config, setConfig] = useState(null);
  const [models, setModels] = useState([]);
  const [youtube, setYoutube] = useState(null);
  const [switching, setSwitching] = useState(false);
  const [connecting, setConnecting] = useState(false);
  const [modelBusy, setModelBusy] = useState(null);
  const [loading, setLoading] = useState(true);
  const writes = useRef(Promise.resolve());
  const modelVersion = useRef(0);

  function accept(result) {
    setConfig(result.config);
    setYoutube(result.youtube);
    modelVersion.current++;
    setModels(result.models);
  }
  async function load() {
    setLoading(true);
    try {
      const result = await call("settings_get");
      accept(result);
      setLang(result.config.language === "pl" ? "pl" : "en");
    } catch (e) {
      notify(e, "error");
    } finally {
      setLoading(false);
    }
  }
  useEffect(() => {
    load();
  }, []);

  // Each patch reads the config from disk and returns a model snapshot.
  // Order writes and model actions so a late snapshot cannot hide a new job.
  function enqueue(task) {
    writes.current = writes.current.then(async () => {
      try {
        await task();
        return true;
      } catch (e) {
        notify(e, "error");
        return false;
      }
    });
    return writes.current;
  }
  function save(patch) {
    return enqueue(async () => accept(await call("settings_set", { patch })));
  }
  async function changeLanguage(language) {
    if (switching || lang === language) return;
    setSwitching(true);
    setLang(language);
    try {
      if (await save({ language }))
        await invoke("set_tray_language", { language });
      else setLang(lang);
    } catch (e) {
      notify(e, "error");
    } finally {
      setSwitching(false);
    }
  }

  const downloading = models.some((m) => m.state === "downloading");
  const isOpen = !!section;
  useEffect(() => {
    if (!isOpen && !downloading) return;
    let active = true;
    let pending = false;
    async function refresh() {
      if (pending) return;
      pending = true;
      const version = modelVersion.current;
      try {
        const next = await call("models_status");
        if (active && version === modelVersion.current) setModels(next);
      } catch (e) {
        if (active) notify(e, "error");
      } finally {
        pending = false;
      }
    }
    if (isOpen) refresh();
    const timer = downloading ? setInterval(refresh, 1000) : undefined;
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [isOpen, downloading]);

  async function manage(action, id) {
    setModelBusy(id);
    await enqueue(async () => {
      const record = await call("model_" + action, { id });
      modelVersion.current++;
      setModels((all) => all.map((m) => (m.id === id ? record : m)));
      if (action === "remove" && record.installed)
        notify(t("externalModel"), "info");
    });
    setModelBusy(null);
  }

  async function connect(disconnect) {
    setConnecting(true);
    try {
      await writes.current;
      setYoutube(
        await call(disconnect ? "youtube_disconnect" : "youtube_connect"),
      );
    } catch (e) {
      notify(e, "error");
    } finally {
      setConnecting(false);
    }
  }

  return {
    section,
    open,
    config,
    loading,
    load,
    save,
    changeLanguage,
    switching,
    models,
    manage,
    modelBusy,
    youtube,
    connect,
    connecting,
    notify,
  };
}

function TextSetting({ label, value, onSave }) {
  const [draft, setDraft] = useState(null);
  return (
    <label>
      {label}
      <input
        type="text"
        value={draft ?? value}
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter") e.target.blur();
        }}
        onBlur={async (e) => {
          const previousDraft = e.target.value;
          const next = previousDraft.trim();
          if (next !== value) await onSave(next);
          setDraft((current) => (current === previousDraft ? null : current));
        }}
      />
    </label>
  );
}

// How many of the newest clips the library lists; search still covers every clip.
function RecentClips({ settings }) {
  const t = useT();
  const value = settings.config.recentClips ?? 30;
  const [draft, setDraft] = useState(null);
  const commit = async () => {
    const n = Math.round(Number(draft));
    setDraft(null);
    if (draft === null || !Number.isFinite(n) || n === value) return;
    await settings.save({ recentClips: Math.min(500, Math.max(5, n)) });
  };
  return (
    <>
      <label className="field">
        <span className="field-label">{t("recentClips")}</span>
        <input
          type="number"
          min="5"
          max="500"
          step="1"
          value={draft ?? value}
          onChange={(e) => setDraft(e.target.value)}
          onBlur={commit}
          onKeyDown={(e) => e.key === "Enter" && e.target.blur()}
        />
      </label>
      <p>{t("recentClipsHint")}</p>
      <label className="toggle">
        {t("hidePublished")}
        <input
          type="checkbox"
          checked={settings.config.hidePublished ?? true}
          onChange={(e) => settings.save({ hidePublished: e.target.checked })}
        />
      </label>
      <p>{t("hidePublishedHint")}</p>
    </>
  );
}

function DefaultPositions({
  defaults,
  captions,
  positions,
  savePosition,
  saveAllDefaults,
}) {
  const t = useT();
  const { lang } = useLanguage();
  function describe(name, pos) {
    if (!pos) return t("factoryDefault");
    const unit = name === "title" ? "percent" : "pixels";
    const look =
      name === "title"
        ? [
            pos.design && (designs[pos.design]?.name?.[lang] ?? pos.design),
            pos.color,
            pos.seconds != null &&
              (pos.seconds
                ? t("fromStart", { seconds: pos.seconds })
                : t("wholeClip")),
          ]
        : name === "captions" && captions?.effect
          ? [
              t("effect." + captions.effect),
              captions.font,
              t("pixels", { value: captions.size }),
            ]
          : [];
    return [
      pos.x != null && "X " + t(unit, { value: pos.x }),
      "Y " + t(unit, { value: pos.y }),
      pos.size && t("size") + " " + t("pixels", { value: pos.size }),
      ...look,
    ]
      .filter(Boolean)
      .join(" · ");
  }
  return (
    <section>
      <h2>
        <SlidersHorizontal />
        {t("defaultPositions")}
      </h2>
      <div
        className="line default-position defaults-all"
        role="group"
        aria-label={t("allDefaults")}
      >
        <div className="spacer">
          <strong>{t("allDefaults")}</strong>
          <small>{t("allDefaultsHint")}</small>
        </div>
        <button
          disabled={!positions.logo && !positions.captions && !positions.title}
          onClick={() => saveAllDefaults()}
        >
          {t("useCurrentClip")}
        </button>
        <button
          disabled={!defaults.logo && !defaults.captions && !defaults.title}
          onClick={() => saveAllDefaults(true)}
        >
          {t("resetPosition")}
        </button>
      </div>
      {[
        ["logo", t("logoLabel")],
        ["captions", t("tab.captions")],
        ["title", t("title")],
      ].map(([name, label]) => (
        <div
          className="line default-position"
          role="group"
          aria-label={label}
          key={name}
        >
          <div className="spacer">
            <strong>{label}</strong>
            <small>{describe(name, defaults[name])}</small>
          </div>
          <button
            disabled={!positions[name]}
            onClick={() => savePosition(name)}
          >
            {t("useCurrentClip")}
          </button>
          <button
            disabled={!defaults[name]}
            onClick={() => savePosition(name, null)}
          >
            {t("resetPosition")}
          </button>
        </div>
      ))}
    </section>
  );
}

function Sources({ settings }) {
  const t = useT();
  const {
    config: { sources },
    save,
    notify,
  } = settings;
  const [pending, setPending] = useState(false);
  async function update(index) {
    setPending(true);
    try {
      if (index != null) {
        await save({ sources: sources.filter((_, i) => i !== index) });
      } else {
        const { path } = await call("pick_folder", { title: t("addFolder") });
        if (path && !sources.includes(path))
          await save({ sources: [...sources, path] });
      }
    } catch (e) {
      notify(e, "error");
    } finally {
      setPending(false);
    }
  }
  return (
    <section>
      <div className="line">
        <h2>
          <FolderOpen />
          {t("sources")}
        </h2>
        <button onClick={() => update()} disabled={pending}>
          <Plus />
          {t("addFolder")}
        </button>
      </div>
      <p>{t("sourcesHint")}</p>
      <ul className="paths">
        {sources.map((path, i) => (
          <li className="line" key={path + i}>
            {path}
            <button
              className="bare"
              title={t("remove")}
              aria-label={t("removeFolder", { path })}
              disabled={pending || sources.length === 1}
              onClick={() => update(i)}
            >
              <Trash2 />
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

function ModelStatus({ model }) {
  const t = useT();
  if (model.state === "downloading") {
    const progress = downloadPercent([model]);
    return (
      <>
        {t("downloading", { progress })}
        <progress aria-label={model.name} value={progress} max="100" />
      </>
    );
  }
  if (model.state === "error")
    return <span className="model-error">{t("error")}</span>;
  return model.installed ? (
    <span className="installed">
      <CircleCheck />
      {t("installed")}
    </span>
  ) : (
    t("missing")
  );
}

function Models({ settings }) {
  const { t, locale } = useLanguage();
  const { models, config, manage, modelBusy, save } = settings;
  const [remove, setRemove] = useState(null);
  const formatSize = (bytes) => {
    if (!bytes) return "—";
    const gb = bytes >= 1e9;
    return new Intl.NumberFormat(locale, {
      style: "unit",
      unit: gb ? "gigabyte" : "megabyte",
      maximumFractionDigits: 2,
    }).format(bytes / (gb ? 1e9 : 1e6));
  };
  return (
    <section>
      <h2 id="models" tabIndex={-1}>
        <Download />
        {t("models")}
      </h2>
      <p>
        {t("modelsFolder")} · {config.models}
      </p>
      <table aria-labelledby="models">
        <thead>
          <tr>
            {["model", "usedFor", "size", "status", "actions"].map((key) => (
              <th key={key} scope="col">
                {t(key)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {models.map((m) => {
            const action =
              m.state === "downloading"
                ? "cancel"
                : m.installed
                  ? "remove"
                  : "download";
            const message = m.error || (!m.installed && m.hint);
            return (
              <React.Fragment key={m.id}>
                <tr>
                  <th scope="row" title={m.path}>
                    {m.name}
                  </th>
                  <td>{m.usedFor.map((use) => t("use." + use)).join(", ")}</td>
                  <td>{formatSize(m.sizeBytes)}</td>
                  <td>
                    <ModelStatus model={m} />
                  </td>
                  <td>
                    {m.downloadable && (
                      <button
                        aria-label={t(action) + " · " + m.name}
                        disabled={!!modelBusy}
                        onClick={() =>
                          action === "remove"
                            ? setRemove(m.id)
                            : manage(action, m.id)
                        }
                      >
                        {modelBusy === m.id && (
                          <LoaderCircle className="spin" />
                        )}
                        {t(action)}
                      </button>
                    )}
                  </td>
                </tr>
                {message && (
                  <tr className="model-note">
                    <td colSpan={5}>{message}</td>
                  </tr>
                )}
                {remove === m.id && (
                  <tr>
                    <td colSpan={5}>
                      <div className="line" role="alert">
                        {t("removeModel", { name: m.name })}
                        <button autoFocus onClick={() => setRemove(null)}>
                          {t("cancel")}
                        </button>
                        <button
                          className="danger"
                          disabled={!!modelBusy}
                          onClick={() => {
                            setRemove(null);
                            manage("remove", m.id);
                          }}
                        >
                          {t("remove")}
                        </button>
                      </div>
                    </td>
                  </tr>
                )}
              </React.Fragment>
            );
          })}
        </tbody>
      </table>
      <TextSetting
        label={t("llamaPath")}
        value={config.llama}
        onSave={(llama) => save({ llama })}
      />
    </section>
  );
}

function Youtube({ settings }) {
  const t = useT();
  const [showGuide, setShowGuide] = useState(false);
  const { youtube, config, save, connect, connecting } = settings;
  const { connected, channel, source } = youtube;
  const data = config.youtube;
  const update = (youtube) => save({ youtube });
  return (
    <section>
      <div className="line">
        <h2>
          <Video />
          {t("YouTube")}
        </h2>
        <span role="status">
          {connected
            ? [t("connected"), channel, t(source)].filter(Boolean).join(" · ")
            : t("disconnected")}
        </span>
        <button disabled={connecting} onClick={() => connect(source === "own")}>
          {connecting && <LoaderCircle className="spin" />}
          {t(source === "own" ? "disconnect" : "connect")}
        </button>
      </div>
      {connecting && source !== "own" && <p role="status">{t("waiting")}</p>}
      {source === "opendeck" && <p>{t("openDeckHint")}</p>}
      <p>
        {t("oauthHelp")}{" "}
        <a
          href="https://github.com/MSpiechowicz/frogius-gaming-clip/blob/main/README.md#youtube"
          target="_blank"
          rel="noopener noreferrer"
          aria-expanded={showGuide}
          aria-controls="youtube-guide"
          onClick={(event) => {
            if (!youtubeGuide || event.ctrlKey || event.metaKey) return;
            event.preventDefault();
            setShowGuide(!showGuide);
          }}
        >
          {t("readme")}
        </a>
      </p>
      <p className="paths" id="youtube-guide" lang="en" hidden={!showGuide}>
        {youtubeGuide
          ?.replaceAll("`", "")
          .replace(/\[(.*?)\]\((.*?)\)/g, "$1 ($2)")}
      </p>
      <TextSetting
        label={t("clientSecrets")}
        value={data.clientSecrets}
        onSave={(clientSecrets) => update({ clientSecrets })}
      />
      <div className="metadata-fields">
        <TextSetting
          label={t("tags")}
          value={data.tags.join(", ")}
          onSave={(text) =>
            update({
              tags: text
                .split(",")
                .map((tag) => tag.trim())
                .filter(Boolean),
            })
          }
        />
        <TextSetting
          label={t("videoLanguage")}
          value={data.language}
          onSave={(language) => update({ language })}
        />
      </div>
      {["madeForKids", "syntheticMedia"].map((key) => (
        <label key={key} className="toggle">
          {t(key)}
          <input
            type="checkbox"
            checked={data[key]}
            onChange={(e) => update({ [key]: e.target.checked })}
          />
        </label>
      ))}
    </section>
  );
}

export function SettingsPanel({
  settings,
  positions,
  savePosition,
  saveAllDefaults,
  languages,
  chooseFolder,
  busy,
  children,
}) {
  const { lang, t } = useLanguage();
  const dialog = useRef();
  const { config, loading, load, section, open, changeLanguage, switching } =
    settings;
  const pages = [
    ["general", Settings],
    ["library", Library],
    ["defaults", SlidersHorizontal],
    ["folders", FolderOpen],
    ["models", Download],
    ["youtube", YoutubeIcon],
  ];
  const page = pages.some(([key]) => key === section) ? section : "general";
  useEffect(() => {
    const el = dialog.current;
    el.showModal();
    return () => el.close();
  }, []);
  useEffect(() => {
    if (section === "models" && config) {
      const heading = dialog.current.querySelector("#models");
      heading.focus();
      heading.scrollIntoView({ block: "start" });
    }
  }, [section, !!config]);

  function trap(event) {
    if (event.key !== "Tab") return;
    const items = dialog.current.querySelectorAll(
      "button:enabled,input:enabled,a[href]",
    );
    const first = items[0],
      last = items[items.length - 1];
    if (event.shiftKey ? event.target === first : event.target === last) {
      event.preventDefault();
      (event.shiftKey ? last : first).focus();
    }
  }

  return (
    <dialog
      className="settings-panel"
      aria-labelledby="settings-heading"
      ref={dialog}
      onClose={() => open(null)}
      onKeyDown={trap}
    >
      <div className="line settings-heading">
        <h2 id="settings-heading">
          <Settings />
          {t("settings")}
        </h2>
        <button
          className="bare"
          aria-label={t("close")}
          onClick={() => dialog.current.close()}
        >
          <X />
        </button>
      </div>
      {config ? (
        <div className="settings-layout">
          <nav className="settings-nav" aria-label={t("settings")}>
            {pages.map(([key, Icon]) => (
              <button
                key={key}
                aria-current={page === key ? "page" : undefined}
                onClick={() => open(key)}
              >
                <Icon />
                {t("page." + key)}
              </button>
            ))}
          </nav>
          <div className="settings-body" data-page={page}>
            {page === "general" && (
              <section>
                <h2>
                  <Languages />
                  {t("language")}
                </h2>
                <div className="seg" role="group" aria-label={t("language")}>
                  {languages.map(([code, label]) => (
                    <button
                      key={code}
                      lang={code}
                      aria-pressed={lang === code}
                      disabled={switching}
                      onClick={() => changeLanguage(code)}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              </section>
            )}
            {page === "library" && (
              <section>
                <h2>
                  <Library />
                  {t("page.library")}
                </h2>
                <RecentClips settings={settings} />
              </section>
            )}
            {page === "defaults" && (
              <DefaultPositions
                defaults={config.defaults}
                captions={config.captions}
                positions={positions}
                savePosition={savePosition}
                saveAllDefaults={saveAllDefaults}
              />
            )}
            {page === "folders" && (
              <>
                <Sources settings={settings} />
                <section>
                  <div className="line">
                    <h2>
                      <FolderCog />
                      {t("output")}
                    </h2>
                    <button disabled={!!busy} onClick={chooseFolder}>
                      {t("change")}
                    </button>
                  </div>
                  <p>{t("outputHint")}</p>
                  <div className="paths">{config.output}</div>
                </section>
              </>
            )}
            {page === "models" && <Models settings={settings} />}
            {page === "youtube" && <Youtube settings={settings} />}
          </div>
        </div>
      ) : (
        <div className="settings-body">
          {loading ? (
            <p>{t("loading")}</p>
          ) : (
            <button onClick={load}>{t("retry")}</button>
          )}
        </div>
      )}
      {children}
    </dialog>
  );
}
