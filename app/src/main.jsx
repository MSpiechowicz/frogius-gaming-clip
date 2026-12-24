import React, { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import {
  FolderCog,
  Languages,
  Settings,
  ChevronRight,
  ChevronLeft,
  ChevronDown,
  CircleCheck,
  CircleAlert,
  Info,
  X,
  FolderOpen,
  Search,
  Scissors,
  Play,
  Pause,
  Volume2,
  VolumeX,
  History,
  Save,
  Download,
  Sparkles,
  Send,
  Film,
  Check,
  CheckCheck,
  Copy,
  ExternalLink,
  CloudUpload,
  LoaderCircle,
  MonitorPlay,
  RotateCcw,
  Trash2,
  Captions,
  ArrowDownUp,
  TriangleAlert,
  PencilLine,
  Plus,
  Crop,
  Palette,
  Type,
  LayoutTemplate,
  Image as ImageIcon,
  CornerDownLeft,
  ArrowRight,
  Undo2,
  Music2,
  Upload,
  Youtube,
} from "lucide-react";
import frog from "../../assets/brand/avatar-bandana-transparent-512.png";
import mark from "../../assets/brand/frogius-wordmark-orange.svg";
import designs from "../../engine/designs.json";
import { LanguageProvider, useLanguage, useT } from "./i18n";
import { call, missingModel } from "./studio";
import { SettingsPanel, useSettings, downloadPercent } from "./Settings";
import "./style.css";

// Words closer than this belong to one phrase; a longer pause keeps
// later captions tied to the audio when a phrase is retimed.
const PAUSE = 0.25;
function phrases(words) {
  const out = [];
  let a = 0;
  for (let k = 1; k <= words.length; k++)
    if (k === words.length || words[k].start - words[k - 1].end >= PAUSE) {
      out.push([a, k - 1]);
      a = k;
    }
  return out;
}
// Share the phrase time between its words by text length.
function spread(list, start, end) {
  const weight = (w) => Math.max(w.word.trim().length, 3);
  const total = list.reduce((n, w) => n + weight(w), 0);
  let t = start;
  return list.map((w) => {
    const s = t;
    t += ((end - start) * weight(w)) / total;
    return { ...w, start: s, end: t };
  });
}
function removeWords(words, drop) {
  return phrases(words).flatMap(([a, b]) => {
    const part = words.slice(a, b + 1);
    const kept = part.filter((_, k) => !drop.has(a + k));
    if (kept.length === part.length || !kept.length) return kept;
    return spread(kept, part[0].start, Math.max(...part.map((w) => w.end)));
  });
}
// Split the word at the caret (at), or add an empty word after it (at null),
// then retime the whole phrase. A following pause gives the new word room.
function addWord(words, i, at, limit) {
  const w = words[i];
  const left = at == null ? w.word : w.word.slice(0, at).trimEnd();
  const right = at == null ? "" : w.word.slice(at).trimStart();
  const gap = (words[i + 1]?.start ?? limit) - w.end;
  const end = w.end + Math.min(Math.max(gap - PAUSE, 0), 0.6);
  const list = [
    ...words.slice(0, i),
    { ...w, word: left },
    { ...w, word: right, start: w.end, end },
    ...words.slice(i + 1),
  ];
  const [a, b] = phrases(list).find(([a, b]) => a <= i && i <= b);
  const part = list.slice(a, b + 1);
  list.splice(
    a,
    part.length,
    ...spread(part, part[0].start, Math.max(...part.map((x) => x.end))),
  );
  return { list, focus: left ? i + 1 : i };
}

const clock = (n) =>
  [Math.floor(n / 60), Math.floor(n % 60)]
    .map((i) => String(i).padStart(2, "0"))
    .join(":");
const date = (n, locale) =>
  new Date(n * 1000).toLocaleString(locale, {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
const sortsFor = (locale) => ({
  new: (a, b) => b.date - a.date,
  old: (a, b) => a.date - b.date,
  az: (a, b) => title(a).localeCompare(title(b), locale, { numeric: true }),
  za: (a, b) => title(b).localeCompare(title(a), locale, { numeric: true }),
  long: (a, b) => b.initial.duration - a.initial.duration,
  short: (a, b) => a.initial.duration - b.initial.duration,
});
const folderOf = (r) => r.path.slice(0, r.path.lastIndexOf("/"));
const title = (r) => r.edit.title || r.name.split(" ·")[0];
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
// Gameplay frame over a still of the full 1920x1080 recording: drag to move, slider for width.
// The picker unmounts with its group page: remember the last clip's
// unapplied frame and loaded still so going back and forth loses neither.
const frameMemory = { id: null, draft: null, from: null, still: null };
function FramePicker({ row, frame, busy, onApply, notify }) {
  const t = useT();
  const base = row.framing.frame;
  const current = frame || base;
  if (frameMemory.id !== row.id)
    Object.assign(frameMemory, {
      id: row.id,
      draft: null,
      from: null,
      still: null,
    });
  // a remembered draft counts only while the applied frame is unchanged
  const remembered =
    frameMemory.draft &&
    frameMemory.from.x === current.x &&
    frameMemory.from.w === current.w
      ? frameMemory.draft
      : null;
  const [draft, setDraftState] = useState(remembered || current);
  const [still, setStill] = useState(frameMemory.still);
  const box = useRef();
  function setDraft(next) {
    Object.assign(frameMemory, { draft: next, from: current });
    setDraftState(next);
  }
  const mounted = useRef(false);
  useEffect(() => {
    // the first run keeps a remembered draft; a new frame or clip resets it
    if (!mounted.current) {
      mounted.current = true;
      return;
    }
    frameMemory.draft = null;
    setDraftState(current);
  }, [row.id, current.x, current.w]);
  useEffect(() => {
    let active = true;
    if (frameMemory.still) {
      setStill(frameMemory.still);
      return;
    }
    setStill(null);
    call("still", { id: row.id })
      .then((url) => {
        if (frameMemory.id === row.id) frameMemory.still = url;
        if (active) setStill(url);
      })
      .catch((e) => active && notify(e, "error"));
    return () => {
      active = false;
    };
  }, [row.id]);
  const clamp = (x, w) => Math.max(0, Math.min(1920 - w, Math.round(x)));
  function resize(w) {
    const center = draft.x + draft.w / 2;
    setDraft({ w, x: clamp(center - w / 2, w) });
  }
  function drag(e) {
    if (busy) return;
    const rect = box.current.getBoundingClientRect();
    const scale = 1920 / rect.width;
    const startX = e.clientX,
      startFrame = draft;
    e.currentTarget.setPointerCapture(e.pointerId);
    const move = (ev) =>
      setDraft({
        w: startFrame.w,
        x: clamp(startFrame.x + (ev.clientX - startX) * scale, startFrame.w),
      });
    const up = () => {
      e.target.removeEventListener("pointermove", move);
      e.target.removeEventListener("pointerup", up);
    };
    e.target.addEventListener("pointermove", move);
    e.target.addEventListener("pointerup", up);
  }
  const changed = draft.x !== current.x || draft.w !== current.w;
  return (
    <div className="frame-picker">
      <div className="frame-still" ref={box}>
        {still ? <img src={still} alt="" /> : <LoaderCircle className="spin" />}
        <div
          className="frame-box"
          role="slider"
          aria-label={t("framePosition")}
          aria-valuemin={0}
          aria-valuemax={1920 - draft.w}
          aria-valuenow={draft.x}
          tabIndex={0}
          onKeyDown={(e) => {
            const step = e.shiftKey ? 64 : 16;
            if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
              e.preventDefault();
              setDraft({
                w: draft.w,
                x: clamp(
                  draft.x + (e.key === "ArrowLeft" ? -step : step),
                  draft.w,
                ),
              });
            }
          }}
          onPointerDown={drag}
          style={{
            left: (draft.x / 1920) * 100 + "%",
            width: (draft.w / 1920) * 100 + "%",
          }}
        />
      </div>
      <label data-setting="frameWidth">
        {t("frameWidth")}{" "}
        <small>
          {t("screenWidth", { width: Math.round((draft.w / 1920) * 100) })}
        </small>
        <Slider
          min="888"
          max="1920"
          step="2"
          value={draft.w}
          disabled={!!busy}
          onChange={(e) => resize(+e.target.value)}
        />
      </label>
      <p>{t("frameHint")}</p>
      <div className="line">
        <button
          disabled={
            !!busy || (draft.x === base.x && draft.w === base.w && !frame)
          }
          onClick={() => (frame ? onApply(base) : setDraft(base))}
        >
          <RotateCcw />
          {t("default")}
        </button>
        <button disabled={!!busy || !changed} onClick={() => onApply(draft)}>
          <Crop />
          {t("applyFrame")}
        </button>
      </div>
    </div>
  );
}
function Dropdown({
  value,
  options,
  onChange,
  icon,
  className = "",
  display,
  label,
  disabled,
}) {
  const [open, setOpen] = useState(false),
    [active, setActive] = useState(0),
    [up, setUp] = useState(false);
  const box = useRef();
  const index = options.findIndex(([v]) => v === value);
  useEffect(() => {
    if (!open) return;
    const away = (e) => !box.current?.contains(e.target) && setOpen(false);
    document.addEventListener("pointerdown", away);
    box.current
      ?.querySelector("[aria-selected=true]")
      ?.scrollIntoView({ block: "nearest" });
    return () => document.removeEventListener("pointerdown", away);
  }, [open]);
  function show() {
    const rect = box.current.getBoundingClientRect();
    const room = Math.min(options.length * 38 + 12, 292);
    setUp(rect.bottom + room > window.innerHeight && rect.top > room);
    setActive(Math.max(0, index));
    setOpen(true);
  }
  function pick(v) {
    setOpen(false);
    if (v !== value) onChange(v);
  }
  function key(e) {
    if (e.key === "Escape" && open) {
      e.stopPropagation();
      setOpen(false);
    } else if (e.key === "Tab") setOpen(false);
    else if (["ArrowDown", "ArrowUp"].includes(e.key)) {
      e.preventDefault();
      if (!open) return show();
      const step = e.key === "ArrowDown" ? 1 : -1;
      setActive((a) => (a + step + options.length) % options.length);
    } else if (open && ["Enter", " "].includes(e.key)) {
      e.preventDefault();
      pick(options[active][0]);
    } else return;
  }
  return (
    <div className={"dropdown " + className} ref={box}>
      <button
        type="button"
        aria-label={label}
        disabled={disabled}
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => (open ? setOpen(false) : show())}
        onKeyDown={key}
      >
        {icon}
        <span>
          {display ?? (index < 0 ? String(value) : options[index][1])}
        </span>
        <ChevronDown className="chevron" aria-hidden="true" />
      </button>
      {open && (
        <ul role="listbox" aria-label={label} className={up ? "up" : ""}>
          {options.map(([v, name], i) => (
            <li
              key={v}
              role="option"
              aria-selected={v === value}
              className={i === active ? "active" : ""}
              onPointerEnter={() => setActive(i)}
              onClick={() => pick(v)}
            >
              <span>{name}</span>
              {v === value && <Check aria-hidden="true" />}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
// Typed seconds: keep the draft while editing, commit on Enter or blur.
function Seconds({ value, onCommit, label }) {
  const t = useT();
  const [draft, setDraft] = useState(null);
  const commit = () => {
    const n = parseFloat(String(draft).replace(",", "."));
    if (draft !== null && Number.isFinite(n)) onCommit(n);
    setDraft(null);
  };
  return (
    <span className="seconds">
      <input
        type="text"
        inputMode="decimal"
        aria-label={label}
        value={draft ?? value.toFixed(2)}
        onFocus={(e) => {
          setDraft(value.toFixed(2));
          e.target.select();
        }}
        onChange={(e) => setDraft(e.target.value)}
        onBlur={commit}
        onKeyDown={(e) => {
          if (e.key === "Enter") e.target.blur();
          if (e.key === "Escape") {
            setDraft(null);
            setTimeout(() => e.target.blur());
          }
        }}
      />
      {t("seconds")}
    </span>
  );
}
function Slider({ min, max, value, ...rest }) {
  const ratio = Math.max(0, Math.min(1, (value - min) / (max - min || 1)));
  return (
    <input
      {...rest}
      type="range"
      min={min}
      max={max}
      value={value}
      style={{ "--fill": ratio * 100 + "%" }}
    />
  );
}
// Where the on-video title breaks: a click on the gap after a word starts line two.
function LineSplit({ title, split, change }) {
  const t = useT();
  const words = title.trim().split(/\s+/).filter(Boolean);
  if (words.length < 2) return null;
  const one = split >= words.length;
  return (
    <div
      className="line-split"
      role="group"
      aria-label={t("splitTitle")}
      data-setting="splitTitle"
    >
      <strong>{t("titleLines")}</strong>
      <div className="split-words">
        {words.map((word, i) => (
          <React.Fragment key={i}>
            <span>{word}</span>
            {i < words.length - 1 && (
              <button
                title={t("startLine")}
                aria-label={t("lineFrom", { word: words[i + 1] })}
                aria-pressed={split === i + 1}
                onClick={() => change(split === i + 1 ? 0 : i + 1)}
              >
                <CornerDownLeft aria-hidden="true" />
              </button>
            )}
          </React.Fragment>
        ))}
      </div>
      <div className="seg">
        <button aria-pressed={!split} onClick={() => change(0)}>
          {t("auto")}
        </button>
        <button aria-pressed={one} onClick={() => change(words.length)}>
          {t("oneLine")}
        </button>
      </div>
    </div>
  );
}

// Caption look (font, size, colours, case) with a rendered sample while its page is open.
function CaptionStyle({ style, patch, notify }) {
  const t = useT();
  const [sample, setSample] = useState("");
  const change = (x) => patch({ captionStyle: { ...style, ...x } });
  useEffect(() => {
    let active = true;
    const handle = setTimeout(
      () =>
        call("sample", { style })
          .then((img) => {
            if (active) setSample(img);
          })
          .catch((e) => notify(e, "error")),
      140,
    );
    return () => {
      active = false;
      clearTimeout(handle);
    };
  }, [style]);
  return (
    <>
      {sample && <img className="sample" src={sample} alt={t("sample")} />}
      <div className="field" data-setting="font">
        <span className="field-label">{t("font")}</span>
        <Dropdown
          label={t("font")}
          value={style.font}
          onChange={(font) => change({ font })}
          options={[
            "Fredoka",
            "DejaVu Sans",
            "Anton",
            "Righteous",
            "Bangers",
            "Bebas Neue",
            "Rubik Mono One",
            "Press Start 2P",
          ].map((font) => [font, t("font." + font)])}
        />
      </div>
      <label className="field" data-setting="captionSize">
        <span className="field-label">
          {t("size")}
          <small>{t("pixels", { value: style.size })}</small>
        </span>
        <Slider
          min={38}
          max={132}
          value={style.size}
          onChange={(e) => change({ size: +e.target.value })}
        />
      </label>
      {style.effect !== "single" && (
        <label className="color-row" data-setting="textColor">
          {t("text")}
          <span>
            <small>{style.color}</small>
            <input
              type="color"
              value={style.color}
              onChange={(e) => change({ color: e.target.value })}
            />
          </span>
        </label>
      )}
      {style.effect !== "plain" && (
        <label className="color-row" data-setting="highlight">
          {t("highlight")}
          <span>
            <small>{style.accent}</small>
            <input
              type="color"
              value={style.accent}
              onChange={(e) => change({ accent: e.target.value })}
            />
          </span>
        </label>
      )}
      <label className="toggle" data-setting="uppercase">
        {t("uppercase")}
        <input
          type="checkbox"
          checked={style.upper}
          onChange={(e) => change({ upper: e.target.checked })}
        />
      </label>
    </>
  );
}
// Dialog for history, word editing and similar short tasks.
function Modal({ open, title, className = "", onClose, children }) {
  const t = useT();
  const ref = useRef();
  useEffect(() => {
    const d = ref.current;
    if (open && !d.open) d.showModal();
    else if (!open && d.open) d.close();
  }, [open]);
  return (
    <dialog
      ref={ref}
      className={"modal " + className}
      aria-label={title}
      onClose={onClose}
    >
      {open && (
        <>
          <div className="line modal-head">
            <h2>{title}</h2>
            <button
              className="bare"
              aria-label={t("close")}
              onClick={() => ref.current.close()}
            >
              <X />
            </button>
          </div>
          <div className="modal-body">{children}</div>
        </>
      )}
    </dialog>
  );
}
// Lower-case, accent-free text so "zolty" finds "żółty".
const norm = (s) =>
  s
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/ł/g, "l");
// Everything the panel search can open: its step, its group page (if any) and extra
// keywords in both languages. The fallback is shown when the setting itself is hidden.
const OPTIONS = [
  {
    id: "start",
    labelKey: "start",
    step: 1,
    kw: "start begin cut trim poczatek przytnij",
  },
  {
    id: "end",
    labelKey: "end",
    step: 1,
    kw: "end finish cut trim koniec przytnij",
  },
  {
    id: "frameWidth",
    labelKey: "frameWidth",
    step: 1,
    group: "frame",
    kw: "crop frame width kadr szerokosc",
  },
  {
    id: "zoom",
    labelKey: "zoom",
    step: 1,
    group: "frame",
    kw: "zoom powiekszenie",
  },
  {
    id: "pan",
    labelKey: "pan",
    step: 1,
    group: "frame",
    kw: "pan horizontal przesuniecie poziom",
  },
  {
    id: "logoPosition",
    labelKey: "logoPosition",
    step: 1,
    group: "logo",
    kw: "logo branding znak",
  },
  {
    id: "resetLogo",
    labelKey: "resetLogo",
    step: 1,
    group: "logo",
    kw: "logo reset przywroc",
  },
  {
    id: "logoDefault",
    labelKey: "saveAsDefault",
    step: 1,
    group: "logo",
    kw: "logo domyslne default zapisz save",
  },
  {
    id: "generateAll",
    labelKey: "generateAll",
    step: 2,
    kw: "ai generate description generuj opis tytul",
  },
  { id: "title", labelKey: "title", step: 2, kw: "title name tytul nazwa" },
  {
    id: "description",
    labelKey: "description",
    step: 2,
    kw: "description hashtags opis hashtagi tagi",
  },
  {
    id: "overlay",
    labelKey: "overlay",
    step: 2,
    kw: "overlay show hide title wyswietl pokaz ukryj tytul",
  },
  {
    id: "titleStyle",
    labelKey: "titleStyle",
    step: 2,
    group: "titleStyle",
    kw: "style design template wzor szablon",
  },
  {
    id: "autoDesign",
    labelKey: "autoDesign",
    step: 2,
    group: "titleStyle",
    kw: "ai auto style design automatyczny",
  },
  {
    id: "autoColor",
    labelKey: "autoColor",
    step: 2,
    group: "titleStyle",
    kw: "ai auto color colour kolor automatyczny",
  },
  {
    id: "accent",
    labelKey: "accent",
    step: 2,
    group: "titleStyle",
    kw: "accent color colour kolor akcent",
  },
  {
    id: "splitTitle",
    labelKey: "splitTitle",
    step: 2,
    group: "titleLayout",
    kw: "line break split lines linie podzial lamanie",
  },
  {
    id: "titlePosition",
    labelKey: "position",
    step: 2,
    group: "titleLayout",
    kw: "position top middle bottom pozycja gora srodek dol",
  },
  {
    id: "titleSize",
    labelKey: "size",
    step: 2,
    group: "titleLayout",
    kw: "size scale rozmiar wielkosc",
  },
  {
    id: "displayTime",
    labelKey: "displayTime",
    step: 2,
    group: "titleLayout",
    kw: "time duration seconds czas wyswietlania sekundy",
  },
  {
    id: "titleDefault",
    labelKey: "saveAsDefault",
    step: 2,
    group: "titleLayout",
    kw: "default domyslne zapisz save",
  },
  {
    id: "speech",
    labelKey: "speech",
    step: 3,
    kw: "captions subtitles speech napisy podpisy mowa",
  },
  {
    id: "effect",
    labelKey: "effect",
    step: 3,
    fallback: "speech",
    kw: "effect animation efekt animacja",
  },
  {
    id: "editWords",
    labelKey: "editWords",
    step: 3,
    fallback: "speech",
    kw: "edit words transcript timestamps edytuj slowa transkrypcja czasy",
  },
  {
    id: "font",
    labelKey: "font",
    step: 3,
    group: "captionLook",
    kw: "font typeface czcionka",
  },
  {
    id: "captionSize",
    labelKey: "size",
    step: 3,
    group: "captionLook",
    kw: "size rozmiar wielkosc",
  },
  {
    id: "textColor",
    labelKey: "text",
    step: 3,
    group: "captionLook",
    kw: "text color colour tekst kolor",
  },
  {
    id: "highlight",
    labelKey: "highlight",
    step: 3,
    group: "captionLook",
    kw: "highlight color wyroznienie kolor",
  },
  {
    id: "uppercase",
    labelKey: "uppercase",
    step: 3,
    group: "captionLook",
    kw: "uppercase capital caps wielkie litery",
  },
  {
    id: "captionPosition",
    labelKey: "captionPosition",
    step: 3,
    group: "captionLook",
    kw: "position drag pozycja przeciagnij",
  },
  {
    id: "captionDefault",
    labelKey: "saveAsDefault",
    step: 3,
    group: "captionLook",
    kw: "default domyslne zapisz save",
  },
  {
    id: "youtubePrivate",
    labelKey: "youtubePrivate",
    step: 4,
    kw: "youtube upload private wyslij prywatnie",
  },
  {
    id: "tiktokManual",
    labelKey: "tiktokManual",
    step: 4,
    kw: "tiktok upload manual wyslij recznie",
  },
  {
    id: "openStudio",
    labelKey: "openStudio",
    step: 4,
    kw: "youtube studio otworz",
  },
  {
    id: "copyDescription",
    labelKey: "copyDescription",
    step: 4,
    kw: "copy description kopiuj opis",
  },
  {
    id: "markPublished",
    labelKey: "markPublished",
    step: 5,
    kw: "mark published oznacz publikacja opublikowano",
  },
];
// The switch that makes a group available: shown instead when the group is hidden.
// Channels a clip can be marked as published on (CHANNELS in studio.py).
const CHANNEL_NAMES = ["YouTube", "TikTok"];
const GATES = {
  titleStyle: "overlay",
  titleLayout: "overlay",
  captionLook: "speech",
};
// Label with the typed text marked.
function Marked({ text, query }) {
  const at = norm(text).indexOf(query);
  if (at < 0 || norm(text).length !== text.length) return text;
  const end = at + query.length;
  return (
    <>
      {text.slice(0, at)}
      <mark>{text.slice(at, end)}</mark>
      {text.slice(end)}
    </>
  );
}
// Search box above the steps: type a setting and jump straight to it.
function OptionSearch({ entries, onPick, inputRef }) {
  const t = useT();
  const [text, setText] = useState("");
  const [focused, setFocused] = useState(false);
  const [active, setActive] = useState(0);
  const query = norm(text.trim());
  // Label hits first, then keyword hits, then step or group name hits.
  const rank = (e) =>
    norm(e.label).includes(query)
      ? 0
      : norm(e.label + " " + e.kw).includes(query)
        ? 1
        : 2;
  const matches = query
    ? entries
        .filter((e) => norm(e.search).includes(query))
        .map((e, i) => [rank(e), i, e])
        .sort((a, b) => a[0] - b[0] || a[1] - b[1])
        .map(([, , e]) => e)
        .slice(0, 8)
    : [];
  const open = focused && !!query;
  function pick(entry) {
    setText("");
    inputRef.current.blur();
    onPick(entry);
  }
  function key(e) {
    if (e.key === "Escape") {
      e.stopPropagation();
      setText("");
      e.currentTarget.blur();
    } else if (["ArrowDown", "ArrowUp"].includes(e.key) && matches.length) {
      e.preventDefault();
      const step = e.key === "ArrowDown" ? 1 : -1;
      setActive((active + step + matches.length) % matches.length);
    } else if (
      e.key === "Enter" &&
      matches[active] &&
      !e.nativeEvent.isComposing
    ) {
      e.preventDefault();
      pick(matches[active]);
    }
  }
  return (
    <div className="option-search">
      <label className="option-search-box">
        <Search aria-hidden="true" />
        <input
          ref={inputRef}
          type="search"
          role="combobox"
          aria-label={t("optionSearchLabel")}
          aria-expanded={open && matches.length > 0}
          aria-controls={open && matches.length ? "option-results" : undefined}
          aria-activedescendant={
            open && matches[active] ? "option-" + matches[active].id : undefined
          }
          autoComplete="off"
          placeholder={t("optionSearch")}
          value={text}
          onChange={(e) => {
            setText(e.target.value);
            setActive(0);
          }}
          onFocus={() => setFocused(true)}
          onBlur={() => setFocused(false)}
          onKeyDown={key}
        />
        <kbd aria-hidden="true">/</kbd>
      </label>
      {open && matches.length > 0 && (
        <ul
          id="option-results"
          className="option-results"
          role="listbox"
          aria-label={t("optionSearchLabel")}
        >
          {matches.map((entry, i) => (
            <li
              key={entry.id}
              id={"option-" + entry.id}
              role="option"
              aria-selected={i === active}
              className={i === active ? "active" : ""}
              onMouseDown={(e) => {
                e.preventDefault();
                pick(entry);
              }}
              onMouseEnter={() => setActive(i)}
            >
              <strong>
                <Marked text={entry.label} query={query} />
              </strong>
              <small>{entry.crumb}</small>
            </li>
          ))}
        </ul>
      )}
      {open && !matches.length && (
        <div className="option-results option-empty" role="status">
          {t("noOptions", { query: text.trim() })}
        </div>
      )}
    </div>
  );
}
// "Customize": one row per group page of a step, with a live summary of its values.
function GroupList({ items, onOpen }) {
  const t = useT();
  if (!items.length) return null;
  return (
    <div className="group-section">
      <h3>{t("customize")}</h3>
      <div className="group-list">
        {items.map(({ id, icon: Icon, name, summary }) => (
          <button
            key={id}
            className="group-row"
            data-group={id}
            onClick={() => onOpen(id)}
          >
            <span className="group-icon">
              <Icon aria-hidden="true" />
            </span>
            <span className="group-text">
              <strong>{name}</strong>
              <small>{summary}</small>
            </span>
            <ChevronRight className="group-chevron" aria-hidden="true" />
          </button>
        ))}
      </div>
    </div>
  );
}
// A group of settings that slides over the step: back button, scrolling body, pinned footer.
function GroupPage({ crumb, title, footer, busy, onBack, children }) {
  const t = useT();
  const back = useRef();
  useEffect(() => back.current.focus({ preventScroll: true }), []);
  return (
    <fieldset className="group-page" disabled={!!busy} aria-label={title}>
      <div className="group-page-head">
        <button ref={back} className="line-btn group-back" onClick={onBack}>
          <ChevronLeft aria-hidden="true" />
          {t("back")}
        </button>
        <div className="group-page-title">
          <small>{crumb}</small>
          <strong>{title}</strong>
        </div>
      </div>
      <div className="step-body group-body">{children}</div>
      {footer && <div className="group-page-foot">{footer}</div>}
    </fieldset>
  );
}
// Save one element's position and look as the default for new clips.
function DefaultRow({ hint, disabled, onSave, setting }) {
  const t = useT();
  return (
    <div className="default-row" data-setting={setting}>
      <button
        className="soft default-save"
        disabled={disabled}
        onClick={onSave}
      >
        <Save />
        {t("saveAsDefault")}
      </button>
      <small>{hint}</small>
    </div>
  );
}
// Segmented control: equal halves/thirds, one pressed.
function Seg({ label, value, options, onChange, setting }) {
  return (
    <div className="field" data-setting={setting}>
      <span className="field-label">{label}</span>
      <div className="seg" role="group" aria-label={label}>
        {options.map(([v, name]) => (
          <button
            key={String(v)}
            aria-pressed={v === value}
            onClick={() => v !== value && onChange(v)}
          >
            {name}
          </button>
        ))}
      </div>
    </div>
  );
}
// Filmstrip under the preview: green handles trim, a click moves the playhead.
function TrimTrack({ duration, start, end, pos, thumb, onTrim, onSeek }) {
  const t = useT();
  const bar = useRef();
  const grab = useRef(null);
  const at = (e) => {
    const r = bar.current.getBoundingClientRect();
    return Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)) * duration;
  };
  const pct = (n) => (100 * n) / (duration || 1) + "%";
  const gap = duration > 120 ? 30 : duration > 40 ? 15 : 5;
  const marks = [];
  for (let n = 0; n < duration - gap * 0.45; n += gap) marks.push(n);
  marks.push(duration);
  return (
    <div className="trim-track">
      <div
        className="filmstrip"
        ref={bar}
        style={{ backgroundImage: `url(${thumb})` }}
        onPointerDown={(e) => {
          if (e.target.dataset.grip) return;
          onSeek(Math.min(end, Math.max(start, at(e))));
        }}
      >
        <div
          className="region"
          style={{ left: pct(start), right: `calc(100% - ${pct(end)})` }}
        >
          {["start", "end"].map((key) => (
            <span
              key={key}
              className="grip"
              data-grip={key}
              role="slider"
              tabIndex={0}
              aria-label={t(key)}
              aria-valuemin={0}
              aria-valuemax={duration}
              aria-valuenow={key === "start" ? start : end}
              onPointerDown={(e) => {
                e.stopPropagation();
                e.currentTarget.setPointerCapture(e.pointerId);
                grab.current = key;
              }}
              onPointerMove={(e) =>
                grab.current === key &&
                e.currentTarget.hasPointerCapture(e.pointerId) &&
                onTrim(key, at(e))
              }
              onLostPointerCapture={() => (grab.current = null)}
              onKeyDown={(e) => {
                const step = e.shiftKey ? 1 : 0.1;
                const now = key === "start" ? start : end;
                if (e.key === "ArrowLeft") onTrim(key, now - step);
                else if (e.key === "ArrowRight") onTrim(key, now + step);
                else return;
                e.preventDefault();
              }}
            />
          ))}
        </div>
        <i className="needle" style={{ left: pct(pos) }} />
      </div>
      <div className="ruler" aria-hidden="true">
        {marks.map((n) => (
          <span key={n} style={{ left: pct(n) }}>
            {clock(n)}
          </span>
        ))}
      </div>
    </div>
  );
}

function App() {
  const { t, lang, locale } = useLanguage();
  const sorts = sortsFor(locale);
  const settings = useSettings(notify);
  const defaults = settings.config?.defaults ?? {};
  const folder = settings.config?.output ?? "";
  const openModels = () => settings.open("models");
  const languages = ["en", "pl"].map((code) => [code, t(code)]);
  const downloads = settings.models.filter((m) => m.state === "downloading");
  const progress = downloadPercent(downloads);
  const revision = useRef(0);
  const stale = useRef(false);
  const searchInput = useRef();
  const returnFocus = useRef("");
  async function chooseFolder() {
    if (dirty) {
      notify(t("saveBeforeFolder"), "info");
      return;
    }
    player.current?.pause();
    setBusy("choose");
    revision.current++;
    try {
      const { path } = await call("pick_folder", { title: t("output") });
      if (!path || folder === path) return;
      if (!(await settings.save({ output: path }))) return;
      setList([]);
      setId("");
      setEdit(null);
      setQuery("");
      setPreview(false);
      setPlay(false);
      setSpeech(null);
      const items = await call("list");
      setList(items);
      if (items.length) {
        setId(items[0].id);
        setEdit(items[0].edit);
        setPos(items[0].edit.start);
        setStep(1);
      }
      notify(t("newFolder"));
    } catch (e) {
      notify(e, "error");
    } finally {
      setBusy("");
    }
  }
  const [list, setList] = useState([]),
    [id, setId] = useState(""),
    [edit, setEdit] = useState(null),
    [step, setStep] = useState(1),
    [historyOpen, setHistoryOpen] = useState(false),
    [wordsOpen, setWordsOpen] = useState(false),
    [group, setGroup] = useState(null),
    [target, setTarget] = useState(null);
  const [busy, setBusy] = useState(""),
    [toasts, setToasts] = useState([]),
    [query, setQuery] = useState(""),
    [loading, setLoading] = useState(true),
    [sort, setSort] = useState(() =>
      sorts[localStorage.getItem("sort")]
        ? localStorage.getItem("sort")
        : "new",
    ),
    [doomed, setDoomed] = useState(null);
  const confirm = useRef();
  useEffect(() => {
    if (doomed) confirm.current?.showModal();
    else confirm.current?.close();
  }, [doomed]);
  async function remove(r) {
    setDoomed(null);
    if (busy) return;
    if (r.id === id) {
      player.current?.pause();
      setPlay(false);
    }
    setBusy("delete");
    revision.current++;
    try {
      await call("delete", { id: r.id });
      const items = await call("list");
      setList(items);
      if (r.id === id) {
        const next = items[0];
        setId(next?.id || "");
        setEdit(next?.edit || null);
        setPreview(false);
        if (next) {
          setPos(next.edit.start);
          setStep(1);
        }
      }
      notify(t("trashed"));
    } catch (e) {
      notify(e, "error");
    } finally {
      setBusy("");
    }
  }
  const [pos, setPos] = useState(0),
    [play, setPlay] = useState(false),
    [mute, setMute] = useState(false),
    [preview, setPreview] = useState(false);
  const player = useRef(),
    timer = useRef(0),
    current = useRef();
  const row = list.find((r) => r.id === id),
    dirty = row && !same(row.edit, edit),
    ready = row && row.export && same(row.rendered, edit),
    final = ready && preview;
  const patch = (x) => {
    setPreview(false);
    setEdit((old) => ({ ...old, ...x }));
  };
  function dismiss(key) {
    setToasts((all) => all.filter((t) => t.key !== key));
  }
  function notify(m, kind = "ok") {
    const key = ++timer.current;
    const text = String(m).replace(/^Error: /, "");
    setToasts((all) => [
      ...all.filter((t) => t.text !== text).slice(-3),
      { key, text, kind },
    ]);
    setTimeout(() => dismiss(key), kind === "error" ? 10000 : 6000);
  }
  function select(r) {
    if (!r || busy) return;
    if (dirty && list.some((item) => item.id === id) && id !== r.id) {
      notify(t("saveBeforeClip"), "info");
      return;
    }
    if (id === r.id) return;
    setId(r.id);
    setEdit(r.edit);
    setPreview(false);
    setPos(r.edit.start);
    setStep(1);
  }
  async function refresh(latest = false) {
    if (busy || document.hidden) {
      stale.current = true;
      return;
    }
    stale.current = false;
    try {
      const version = revision.current;
      let items = await call("list");
      if (version !== revision.current) return;
      setList(items);
      // Reload inherited positions without replacing unsaved edits.
      const active = current.current;
      const updated = items.find((r) => r.id === active.row?.id);
      if (updated && !active.dirty && !same(updated.edit, active.row.edit))
        setEdit(updated.edit);
      if (items.length && (latest || !items.some((r) => r.id === id)))
        select(items[0]);
    } catch (e) {
      notify(e, "error");
    } finally {
      setLoading(false);
    }
  }
  async function action(op, extra = {}) {
    if (busy) return;
    setBusy(op);
    try {
      const result = await call(op, { id, edit, ...extra });
      if (["ai", "design", "color", "reframe"].includes(op)) {
        player.current?.pause();
        if (!final) seek(edit.start);
        patch(result);
        notify(
          op === "reframe"
            ? t("cropChanged")
            : op === "ai"
              ? t("checkTitle")
              : op === "design"
                ? t("stylePicked", {
                    name: designs[result.titleStyle.design].name[lang],
                  })
                : t("colorPicked"),
        );
      } else if (op === "copy") notify(t("copied"));
      else if (result.id) {
        setList((l) => l.map((r) => (r.id === id ? result : r)));
        setEdit(result.edit);
        if (op === "export") {
          setPreview(true);
          setStep(4);
          notify(t("exportReady"));
        } else notify(op === "save" ? t("saved") : result.history[0].label);
      }
    } catch (e) {
      notify(e, "error");
    } finally {
      setBusy("");
    }
  }
  current.current = { refresh, action, row, dirty };
  // A change that arrived during an action or while hidden is picked up right after.
  useEffect(() => {
    if (!busy && stale.current) refresh();
  }, [busy]);
  useEffect(() => {
    async function start(flag) {
      if (flag === "--folder") await call("folder");
      await refresh();
      if (flag === "--ai")
        setTimeout(
          () => current.current.row && current.current.action("ai"),
          300,
        );
      if (flag === "--check-preview") {
        const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
        const until = async (test, name) => {
          for (let i = 0; i < 95; i++) {
            if (test()) return;
            await wait(80);
          }
          throw Error(name);
        };
        let result = "ok";
        try {
          await until(
            () =>
              player.current?.readyState >= 2 &&
              document.querySelector(".item img")?.naturalWidth &&
              document.querySelector(".brand img")?.naturalWidth,
            "load",
          );
          setEdit((e) => ({
            ...e,
            title: "Praca i czekanie",
            overlay: true,
            subtitles: false,
            titleStyle: { ...e.titleStyle, seconds: 0 },
          }));
          await until(
            () => document.querySelector("img.title")?.naturalWidth,
            "title image",
          );
          const openStep = (n) =>
            document
              .querySelector(`.step[data-step="${n}"] .step-head`)
              .click();
          const groupRow = (name) =>
            document.querySelector(`.group-row[data-group="${name}"]`);
          openStep(2);
          await until(() => groupRow("titleStyle"), "title step");
          groupRow("titleStyle").click();
          await until(
            () => document.querySelector(".group-page .designs"),
            "title style page",
          );
          await until(() => {
            const images = [...document.querySelectorAll(".designs img")];
            return (
              images.length === Object.keys(designs).length &&
              images.every((img) => img.naturalWidth)
            );
          }, "style gallery");
          const oldSrc = document.querySelector("img.title").src;
          document.querySelector(".designs button[aria-pressed=false]").click();
          await until(
            () => document.querySelector("img.title")?.src !== oldSrc,
            "change style",
          );
          // back closes the page and returns to the row that opened it
          document.querySelector(".group-back").click();
          await until(
            () => !document.querySelector(".group-page"),
            "close style page",
          );
          await until(
            () => document.activeElement === groupRow("titleStyle"),
            "return focus",
          );
          groupRow("titleLayout").click();
          await until(
            () => document.querySelector(".group-page .seg"),
            "title layout page",
          );

          for (const input of document.querySelectorAll(
            ".step-body input:not([type]),.step-body .dropdown > button,.step-body .seg,.search,.option-search-box,.group-page-foot button,.rail-tools .sort > button",
          )) {
            if (input.offsetHeight !== 38)
              throw Error("control height " + input.offsetHeight);
          }
          for (const sw of document.querySelectorAll(".toggle input")) {
            if (sw.offsetWidth !== 36 || sw.offsetHeight !== 20)
              throw Error("switch size");
          }
          // "/" focuses the search; Enter on a match opens its page and rings the setting
          document.body.dispatchEvent(
            new KeyboardEvent("keydown", { key: "/", bubbles: true }),
          );
          const finder = document.querySelector(".option-search input");
          await until(() => document.activeElement === finder, "focus search");
          Object.getOwnPropertyDescriptor(
            HTMLInputElement.prototype,
            "value",
          ).set.call(finder, "zoom");
          finder.dispatchEvent(new Event("input", { bubbles: true }));
          await until(
            () => document.querySelector(".option-results li"),
            "search results",
          );
          finder.dispatchEvent(
            new KeyboardEvent("keydown", { key: "Enter", bubbles: true }),
          );
          await until(
            () =>
              document.querySelector('.step[data-step="1"].open') &&
              document.querySelector(
                '.group-page [data-setting="zoom"].setting-flash',
              ),
            "reveal zoom",
          );
          await until(
            () =>
              document.activeElement?.matches('[data-setting="zoom"] input'),
            "focus zoom",
          );
          // Escape from the focused setting closes the page
          document.activeElement.dispatchEvent(
            new KeyboardEvent("keydown", { key: "Escape", bubbles: true }),
          );
          await until(
            () => !document.querySelector(".group-page"),
            "escape closes page",
          );
          openStep(3);
          await until(
            () => document.querySelector(".step-body .toggle input"),
            "captions step",
          );
          // the check starts with captions off: switch them on first
          document.querySelector(".step-body .toggle input").click();
          await until(
            () => document.querySelector(".edit-captions"),
            "enable captions",
          );
          document.querySelector(".edit-captions").click();
          await until(
            () => document.querySelector(".word-list input")?.offsetHeight,
            "transcript fields",
          );
          let firstWord = document.querySelector(".word-list input");
          const listBox = firstWord
            .closest(".word-list")
            .getBoundingClientRect();
          const fieldBox = firstWord.getBoundingClientRect();
          const hintBox = document
            .querySelector(".transcript small")
            .getBoundingClientRect();
          if (
            !firstWord.value ||
            fieldBox.width < 150 ||
            fieldBox.bottom > Math.min(window.innerHeight, listBox.bottom) ||
            fieldBox.left < listBox.left ||
            fieldBox.right > listBox.right ||
            listBox.top < hintBox.bottom ||
            document.elementFromPoint(
              fieldBox.x + fieldBox.width / 2,
              fieldBox.y + fieldBox.height / 2,
            ) !== firstWord
          )
            throw Error(
              "word not visible " +
                JSON.stringify({ listBox, fieldBox, hintBox }),
            );
          await until(
            () => document.querySelector(".live-caption")?.naturalWidth,
            "live captions",
          );
          document.querySelector(".modal-done").click();
          await until(
            () => !document.querySelector(".word-list"),
            "close words",
          );
          await until(() => groupRow("captionLook"), "caption controls");
          groupRow("captionLook").click();
          await until(
            () =>
              document.querySelector(".group-page img.sample")?.naturalWidth,
            "caption sample",
          );
          document.querySelector(".group-back").click();
          await until(
            () => !document.querySelector(".group-page"),
            "close caption page",
          );
          openStep(1);
          await until(() => document.querySelector(".trim-fields"), "cut step");
          if (document.querySelector(".group-page")) throw Error("open page");
          openStep(3);
          await until(
            () => document.querySelector(".edit-captions"),
            "back to captions",
          );
          document.querySelector(".edit-captions").click();
          await until(
            () => document.querySelector(".word-list input"),
            "reopen words",
          );
          document.querySelector(".modal-done").click();
          await until(
            () => !document.querySelector(".word-list"),
            "close words again",
          );
          document.querySelector(".step-body .toggle input").click();
          await until(
            () => !document.querySelector(".edit-captions"),
            "disable captions",
          );
          document.querySelector(".step-body .toggle input").click();
          await until(
            () => document.querySelector(".live-caption")?.naturalWidth,
            "re-enable captions",
          );
          document.querySelector(".edit-captions").click();
          await until(
            () => document.querySelector(".word-list input"),
            "words after re-enable",
          );
          firstWord = document.querySelector(".word-list input");
          const beforeEdit = document.querySelector(".live-caption").src;
          firstWord.focus();
          Object.getOwnPropertyDescriptor(
            HTMLInputElement.prototype,
            "value",
          ).set.call(firstWord, "Żaba");
          firstWord.dispatchEvent(new Event("input", { bubbles: true }));
          await until(
            () =>
              document.querySelector(".live-caption")?.naturalWidth &&
              document.querySelector(".live-caption").src !== beforeEdit,
            "edited caption",
          );
          const region = document.querySelector(".filmstrip .region");
          const [a, b] = document.querySelectorAll(".filmstrip .grip");
          if (
            region.style.left !== "0%" ||
            Number(a.getAttribute("aria-valuenow")) !== 0 ||
            Math.abs(
              Number(b.getAttribute("aria-valuenow")) -
                Number(b.getAttribute("aria-valuemax")),
            ) > 0.01
          )
            throw Error("trim positions");
          // the preview is inert behind the words dialog
          document.querySelector(".modal-done").click();
          await until(
            () => !document.querySelector(".word-list"),
            "close before play",
          );
          const v = player.current;
          v.muted = true;
          const click = () => document.querySelector(".play").click();
          const begin = v.currentTime;
          click();
          await until(() => v.currentTime > begin + 0.25, "play");
          click();
          await until(() => v.paused, "pause");
          v.currentTime = v.duration * 0.55;
          await until(() => !v.seeking, "seek");
          await until(
            () =>
              Math.abs(
                Number(document.querySelector(".controls input").value) -
                  v.currentTime,
              ) < 0.08,
            "seek position",
          );
          const mid = v.currentTime;
          click();
          await until(() => v.currentTime > mid + 0.3, "resume");
          click();
          await until(() => v.paused, "second pause");
          v.currentTime = 0;
          await until(() => !v.seeking, "rewind");
          click();
          await until(
            () => v.currentTime > Math.min(5, v.duration * 0.5),
            "replay",
          );
          click();
          await wait(250);
          if (document.querySelector(".toast")) throw Error("notification");
          document.querySelector(".edit-captions").click();
          await until(
            () => document.querySelector(".word-list input"),
            "words for editing",
          );
          const rows = () => document.querySelectorAll(".word-list input");
          const count = rows().length;
          document.querySelector(".delete-word").click();
          await until(() => rows().length === count - 1, "delete word");
          if (rows().length) {
            const field = rows()[0];
            const remaining = Array.from(rows())
              .slice(1)
              .filter((el) => el.value.trim()).length;
            Object.getOwnPropertyDescriptor(
              HTMLInputElement.prototype,
              "value",
            ).set.call(field, "");
            field.dispatchEvent(new Event("input", { bubbles: true }));
            await until(
              () => document.querySelector(".delete-skipped:enabled"),
              "skipped word",
            );
            document.querySelector(".delete-skipped").click();
            await until(
              () => rows().length === remaining,
              "delete skipped words",
            );
          }
          if (rows().length) {
            const list = document.querySelector(".word-list");
            const bin = document
              .querySelector(".delete-word")
              .getBoundingClientRect();
            if (list.getBoundingClientRect().right - bin.right < 12)
              throw Error("scrollbar over bin");
            const n = rows().length;
            const set = (el, text) => {
              Object.getOwnPropertyDescriptor(
                HTMLInputElement.prototype,
                "value",
              ).set.call(el, text);
              el.dispatchEvent(new Event("input", { bubbles: true }));
            };
            set(rows()[0], "ab cd");
            await until(() => rows()[0].value === "ab cd", "type phrase");
            rows()[0].focus();
            rows()[0].setSelectionRange(2, 2);
            rows()[0].dispatchEvent(
              new KeyboardEvent("keydown", { key: "Enter", bubbles: true }),
            );
            await until(
              () =>
                rows().length === n + 1 &&
                rows()[0].value === "ab" &&
                rows()[1].value === "cd",
              "split word",
            );
            document.querySelector(".insert-word").click();
            await until(
              () => rows().length === n + 2 && !rows()[1].value,
              "insert word",
            );
          }
        } catch (e) {
          const v = player.current;
          result = JSON.stringify([
            e.message,
            v?.videoWidth,
            v?.networkState,
            v?.currentTime,
            v?.readyState,
            v?.error?.message,
            document.querySelector(".toast")?.innerText,
          ]);
        }
        invoke("probe", { result });
      }
    }
    invoke("startup")
      .then(start)
      .catch((e) => notify(e, "error"));
    // The Rust side watches the clip folder and emits "library" on every change.
    const changed = listen("library", () => current.current.refresh());
    const back = () => stale.current && current.current.refresh();
    document.addEventListener("visibilitychange", back);
    window.addEventListener("focus", back);
    const poll = setInterval(() => current.current.refresh(), 60000);
    const listener = listen("shortcut", ({ payload }) => {
      if (payload === "--folder")
        call("folder").catch((e) => notify(e, "error"));
      else if (payload === "--ai" && current.current.row)
        current.current.action("ai");
      else current.current.refresh(payload === "--latest");
    });
    return () => {
      clearInterval(poll);
      listener.then((fn) => fn());
      changed.then((fn) => fn());
      document.removeEventListener("visibilitychange", back);
      window.removeEventListener("focus", back);
    };
  }, []);
  const from = final ? 0 : edit?.start || 0,
    to = final ? edit.end - edit.start : edit?.end || 0;
  const [speech, setSpeech] = useState(null);
  const [strip, setStrip] = useState(null);
  const [retry, setRetry] = useState(0);
  const enabled = !!(row && edit?.subtitles && !final);
  const words = edit?.words ?? (speech?.id === id ? speech.words : null);
  const needsSpeech = enabled && !words && !settings.loading;
  const whisperReady = settings.models.some(
    (m) => m.id === "whisper" && m.installed,
  );
  useEffect(() => {
    if (!needsSpeech) return;
    setSpeech(null);
    let active = true;
    call("transcript", { id })
      .then((words) => {
        if (active) setSpeech({ id, words });
      })
      .catch((error) => {
        if (active) setSpeech({ id, error: String(error) });
      });
    return () => {
      active = false;
    };
  }, [needsSpeech, id, retry, whisperReady]);
  useEffect(() => {
    setStrip(null);
    if (!enabled || !words?.length) return;
    let active = true;
    const timer = setTimeout(() => {
      // Keep the fallback available when the user resets a dragged caption.
      call("captionPreview", { id, edit: { ...edit, words, captionY: null } })
        .then((data) => {
          if (active) setStrip({ id, ...data });
        })
        .catch((error) => {
          if (active) setStrip({ id, error: String(error) });
        });
    }, 250);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [
    enabled,
    id,
    words,
    edit?.captionStyle,
    from,
    to,
    edit?.zoom,
    edit?.logo,
    edit?.frame,
    defaults.captions?.y,
    retry,
  ]);
  const track = strip?.id === id ? strip : null;
  const captionY = edit?.captionY ?? defaults.captions?.y ?? track?.y;
  const caption =
    enabled &&
    pos < to &&
    track?.frames?.find((f) => pos - from >= f.start && pos - from < f.end);
  const captionError =
    track?.error || (!words && speech?.id === id && speech.error);
  const modelError = missingModel(captionError, lang);
  const modelHelp = enabled && modelError && (
    <div role="alert">
      {modelError}
      <button onClick={openModels}>{t("openSettings")}</button>
    </div>
  );
  function jumpToWord(w) {
    player.current?.pause();
    seek(
      Math.min(
        to,
        Math.max(from, w.start) +
          Math.min(0.03, (w.end - Math.max(from, w.start)) / 2),
      ),
    );
  }
  const [focusSpeech, setFocusSpeech] = useState(false);
  function openCaptions() {
    player.current?.pause();
    setStep(3);
    setPreview(false);
    if (!edit.subtitles) patch({ subtitles: true });
    setFocusSpeech(true);
  }
  useEffect(() => {
    if (!focusSpeech) return;
    if (step !== 3 || !enabled) {
      setFocusSpeech(false);
      return;
    }
    if (!words || !player.current?.readyState) return;
    const visible = words.filter(
      (w) => w.end > from && w.start < to && w.end > w.start && w.word.trim(),
    );
    const target =
      visible.find((w) => w.start <= pos && pos < w.end) ??
      visible.find((w) => w.start >= pos) ??
      visible[0];
    if (target) {
      jumpToWord(target);
      const input = document.querySelector(
        `.word-list input[data-word="${words.indexOf(target)}"]`,
      );
      if (input)
        input.parentElement.parentElement.scrollTop =
          input.parentElement.offsetTop;
    }
    setFocusSpeech(false);
  }, [focusSpeech, step, enabled, words, from, to, pos]);
  function openWords() {
    setWordsOpen(true);
    openCaptions();
  }
  const showWords = wordsOpen && enabled && !!words;
  const activeWord = showWords
    ? words.findIndex((w) => pos >= w.start && pos < w.end)
    : -1;
  const skipped = showWords
    ? words.filter(
        (w) =>
          w.end > from && w.start < to && w.end > w.start && !w.word.trim(),
      )
    : [];
  const [focusWord, setFocusWord] = useState(null);
  useEffect(() => {
    if (focusWord == null) return;
    const input = document.querySelector(
      `.word-list input[data-word="${focusWord}"]`,
    );
    if (input) {
      input.focus();
      input.setSelectionRange(0, 0);
    }
    setFocusWord(null);
  }, [focusWord, words]);
  function insertWord(i, at) {
    const { list, focus } = addWord(words, i, at, to);
    patch({ words: list });
    setFocusWord(focus);
  }
  const wordList = React.useMemo(
    () =>
      showWords && (
        <div className="word-list">
          {words.map(
            (w, i) =>
              w.end > from &&
              w.start < to &&
              w.end > w.start && (
                <React.Fragment key={i}>
                  <div className={activeWord === i ? "speaking" : ""}>
                    <button onClick={() => jumpToWord(w)} title={t("jumpWord")}>
                      {clock(w.start)}.{Math.floor(w.start * 10) % 10}
                    </button>
                    <input
                      data-word={i}
                      aria-label={t("word", { number: i + 1 })}
                      value={w.word}
                      maxLength={120}
                      placeholder={t("skipped")}
                      onFocus={() => jumpToWord(w)}
                      onKeyDown={(e) => {
                        if (e.key !== "Enter" || e.nativeEvent.isComposing)
                          return;
                        e.preventDefault();
                        const at = e.target.selectionStart;
                        insertWord(i, at >= w.word.length ? null : at);
                      }}
                      onChange={(e) =>
                        patch({
                          words: words.map((item, k) =>
                            k === i
                              ? {
                                  ...item,
                                  word: e.target.value,
                                }
                              : item,
                          ),
                        })
                      }
                    />
                    <button
                      className="delete-word"
                      title={t("deleteWord")}
                      aria-label={t("deleteEntry", { number: i + 1 })}
                      onClick={() =>
                        patch({ words: removeWords(words, new Set([i])) })
                      }
                    >
                      <Trash2 />
                    </button>
                  </div>
                  <span className="insert-gap">
                    <button
                      className="insert-word"
                      title={t("insertBelow")}
                      aria-label={t("insertAfter", { number: i + 1 })}
                      onClick={() => insertWord(i, null)}
                    >
                      <Plus /> {t("insertWord")}
                    </button>
                  </span>
                </React.Fragment>
              ),
          )}
        </div>
      ),
    [showWords, words, from, to, activeWord, t],
  );
  const frame = final ? null : edit?.frame || null;
  const file = final
    ? row.export
    : row?.source && row.source + (frame ? "#" + frame.x + "x" + frame.w : "");
  const [media, setMedia] = useState(null);
  useEffect(() => {
    if (!file) return;
    let active = true;
    invoke("preview", { id, export: !!final, frame })
      .then((url) => {
        if (active) setMedia({ file, url });
      })
      .catch((e) => {
        if (active) notify(e, "error");
      });
    return () => {
      active = false;
    };
  }, [file]);
  useEffect(() => {
    if (!play) return;
    let frame;
    const update = () => {
      const v = player.current;
      if (!v || v.paused) return;
      if (!v.seeking) {
        setPos(Math.min(to, v.currentTime));
        if (v.currentTime >= to) {
          v.pause();
          return;
        }
      }
      frame = requestAnimationFrame(update);
    };
    frame = requestAnimationFrame(update);
    return () => cancelAnimationFrame(frame);
  }, [play, to]);
  function seek(v) {
    if (player.current) {
      player.current.currentTime = Math.min(v, player.current.duration || v);
      setPos(v);
    }
  }
  useEffect(() => {
    function key(e) {
      if (
        !row ||
        busy ||
        settings.section ||
        doomed ||
        historyOpen ||
        wordsOpen
      )
        return;
      // "/" jumps to the settings search unless the user is typing somewhere
      if (
        e.key === "/" &&
        !e.ctrlKey &&
        !e.altKey &&
        !e.metaKey &&
        !e.target.closest("input,textarea,select,[contenteditable]")
      ) {
        e.preventDefault();
        searchInput.current?.focus();
        searchInput.current?.select();
        return;
      }
      if (e.key === "Escape" && shownGroup && !e.defaultPrevented) {
        closeGroup();
        return;
      }
      if (e.target.matches("input,textarea,select,button")) return;
      if (e.code === "Space") {
        e.preventDefault();
        toggle();
      }
      // I / O set the trim start / end at the playhead
      if (!e.ctrlKey && !e.altKey && !e.metaKey && !final) {
        if (e.key === "i" || e.key === "I") trimTo("start", pos);
        if (e.key === "o" || e.key === "O") trimTo("end", pos);
      }
      if (e.ctrlKey && e.key === "s") {
        e.preventDefault();
        action("save");
      }
    }
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  });
  function toggle() {
    const p = player.current;
    if (!p || !p.src) return;
    if (!p.paused) return p.pause();
    if (p.currentTime >= to - 0.05 || p.currentTime < from) seek(from);
    p.play().catch((e) => {
      if (
        player.current !== p ||
        (e.name === "AbortError" && p.paused && !p.error)
      )
        return;
      notify(t("playbackFailed", { name: e.name }), "error");
    });
  }
  const style = edit?.titleStyle && {
    x: 50,
    y: 25,
    size: 100,
    ...defaults.title,
    ...edit.titleStyle,
  };
  const [label, setLabel] = useState(null);
  const drag = useRef(null);
  const [guide, setGuide] = useState(null);
  // snap to the centre within this many percent / 1920-px units
  const snap = (n, centre, near) => (Math.abs(n - centre) <= near ? centre : n);
  const changeStyle = (values) => {
    patch({ titleStyle: { ...style, ...values } });
    if (!play && !final && style.seconds && pos >= from + style.seconds)
      seek(from);
  };
  useEffect(() => {
    if (!edit?.overlay || !edit.title.trim() || !style) {
      setLabel(null);
      return;
    }
    let active = true;
    const handle = setTimeout(
      () =>
        call("label", { edit: { title: edit.title, titleStyle: style } })
          .then((data) => {
            if (active) setLabel(data);
          })
          .catch((e) => {
            if (active) notify(e, "error");
          }),
      90,
    );
    return () => {
      active = false;
      clearTimeout(handle);
    };
  }, [
    edit?.title,
    edit?.overlay,
    style?.size,
    style?.color,
    style?.design,
    style?.split,
  ]);
  function moveTitle(e) {
    const d = drag.current;
    if (!d || d.resize || !e.currentTarget.hasPointerCapture(e.pointerId))
      return;
    const limit = (n) => Math.min(100, Math.max(0, Math.round(n)));
    changeStyle({
      x: snap(limit(d.x + ((e.clientX - d.startX) * 100) / d.w), 50, 2),
      y: snap(limit(d.y + ((e.clientY - d.startY) * 100) / d.h), 50, 2),
    });
  }
  // corner handles scale the title around its centre, within the size slider range
  function resizeTitle(e) {
    const d = drag.current;
    if (!d?.resize || !e.currentTarget.hasPointerCapture(e.pointerId)) return;
    const ratio = Math.hypot(e.clientX - d.cx, e.clientY - d.cy) / d.d0;
    const size = Math.min(112, Math.max(36, Math.round(d.size * ratio)));
    if (size !== style.size) changeStyle({ size });
  }
  // Typed or dragged trim points move the playhead with them.
  function trimTo(key, value) {
    let n = Math.min(row.initial.duration, Math.max(0, value));
    n =
      key === "end"
        ? Math.max(edit.start + 0.1, n)
        : Math.min(edit.end - 0.1, n);
    n = Math.round(n * 100) / 100;
    patch({ [key]: n });
    player.current?.pause();
    if (!final) seek(n);
  }
  function revert() {
    setEdit(row.edit);
    setPreview(false);
    seek(row.edit.start);
  }
  // clips cut from the same recording share its folder; number them only then
  const recordings = {};
  for (const r of list)
    recordings[folderOf(r)] = (recordings[folderOf(r)] || 0) + 1;
  const hidePublished = settings.config?.hidePublished ?? true;
  const filtered = list
    .filter(
      (r) =>
        !(hidePublished && Object.values(r.published || {}).some(Boolean)) &&
        (r.name + " " + r.edit.title)
          .toLowerCase()
          .includes(query.toLowerCase()),
    )
    .sort(sorts[sort]);
  // logo group added by the editor, in 1080×1920 px (mirrors LOGO_W/H in studio.py)
  const LOGO_W = 364,
    LOGO_H = 150,
    LOGO_CENTRE = (1080 - LOGO_W) / 2;
  const logoCorner = (logo) => ({ x: logo === "right" ? 660 : 40, y: 64 });
  const movableLogo = row?.unbranded || edit?.logo !== "original";
  const cropLogo = !row?.unbranded && edit?.logo !== "original";
  const zoom = Math.max(edit?.zoom || 1, cropLogo ? 1.15 : 1);
  const defaultLogo = defaults.logo ?? logoCorner(edit?.logo);
  const logoAt = movableLogo
    ? (edit?.logoPos ?? defaultLogo)
    : logoCorner(edit?.logo);
  const logoMoved = logoAt.x !== defaultLogo.x || logoAt.y !== defaultLogo.y;
  const positions = {
    logo: row && movableLogo && edit?.logo !== "off" && logoAt,
    captions: row && edit?.subtitles && captionY != null && { y: captionY },
    title: row &&
      edit?.overlay &&
      edit.title.trim() &&
      style && {
        x: style.x,
        y: style.y,
        size: style.size,
        design: style.design,
        color: style.color,
        seconds: style.seconds,
        autoDesign: style.autoDesign,
        autoColor: style.autoColor,
      },
  };
  // A default is the whole look: position plus style. Captions keep their style in config.captions.
  async function savePosition(name, value = positions[name]) {
    const patch = { defaults: { [name]: value } };
    if (name === "captions") patch.captions = value ? edit.captionStyle : {};
    if (await settings.save(patch)) {
      notify(t(value ? "positionSaved" : "positionReset"));
      revision.current++;
      current.current.refresh();
    }
  }
  // One click: store every default the current clip can provide, or restore all factory defaults.
  async function saveAllDefaults(reset = false) {
    const names = ["logo", "captions", "title"];
    const chosen = reset ? names : names.filter((name) => positions[name]);
    if (!chosen.length) return;
    const patch = {
      defaults: Object.fromEntries(
        chosen.map((name) => [name, reset ? null : positions[name]]),
      ),
    };
    if (reset) patch.captions = {};
    else if (positions.captions) patch.captions = edit.captionStyle;
    if (await settings.save(patch)) {
      notify(t(reset ? "allDefaultsReset" : "allDefaultsSaved"));
      revision.current++;
      current.current.refresh();
    }
  }
  const notifications = (
    <div className="toasts" aria-live="polite">
      {toasts.map((toast) => {
        const missing =
          toast.kind === "error" && missingModel(toast.text, lang);
        return (
          <div
            key={toast.key}
            role="status"
            className={"toast " + toast.kind}
            onClick={() => dismiss(toast.key)}
          >
            {toast.kind === "error" ? (
              <CircleAlert />
            ) : toast.kind === "info" ? (
              <Info />
            ) : (
              <CircleCheck />
            )}
            <span>{missing || toast.text}</span>
            {missing && (
              <button onClick={openModels}>{t("openSettings")}</button>
            )}
            <button className="bare close" aria-label={t("close")}>
              <X />
            </button>
          </div>
        );
      })}
      {busy && (
        <div className="toast busy">
          <LoaderCircle className="spin" />
          <span>
            {busy === "ai"
              ? t("busy.ai")
              : ["design", "color"].includes(busy)
                ? t("busy.design")
                : busy === "export"
                  ? t("busy.export")
                  : busy === "reframe"
                    ? t("busy.reframe")
                    : busy === "delete"
                      ? t("busy.delete")
                      : busy === "save"
                        ? t("busy.save")
                        : t("busy.other")}
          </span>
        </div>
      )}
    </div>
  );
  const recent = settings.config?.recentClips ?? 30;
  const searching = !!query.trim();
  const shown = searching ? filtered : filtered.slice(0, recent);
  const stepNames = [
    t("step.cut"),
    t("step.title"),
    t("step.captions"),
    t("step.publish"),
    t("step.published"),
  ];
  const publishedOn = CHANNEL_NAMES.filter((c) => row?.published?.[c]);
  const effects = Object.entries({
    words: t("effect.words"),
    plain: t("effect.plain"),
    box: t("effect.box"),
    glow: t("effect.glow"),
    pop: t("effect.pop"),
    single: t("effect.single"),
  });
  const summaries = edit && [
    clock(edit.start) + " – " + clock(edit.end),
    edit.title || t("addTitle"),
    edit.subtitles
      ? t("on") +
        " · " +
        (effects.find(([k]) => k === edit.captionStyle?.effect)?.[1] ?? "")
      : t("off"),
    ready ? t("mp4Exported") : t("mp4Format"),
    publishedOn.length
      ? t("published") + " · " + publishedOn.join(", ")
      : t("notPublished"),
  ];
  const titleY = style && style.x === 50 ? style.y : null;
  const logoOptions = [
    ["original", t(row?.unbranded ? "default" : "original")],
    ["left", t("left")],
    ["right", t("right")],
    ["off", t("hide")],
  ];
  const framed = edit?.frame || row?.framing?.frame;
  // The settings pages opened from a step's "Customize" list; a falsy entry is unavailable.
  const groups = edit &&
    row && {
      frame: {
        step: 1,
        icon: Crop,
        name: t("group.frame"),
        summary: [
          framed &&
            t("screenWidth", { width: Math.round((framed.w / 1920) * 100) }),
          t("zoom") + " " + t("percent", { value: Math.round(zoom * 100) }),
        ]
          .filter(Boolean)
          .join(" · "),
        body: (
          <>
            {row.framing && (
              <FramePicker
                row={row}
                frame={edit.frame}
                busy={busy}
                notify={notify}
                onApply={(frame) => action("reframe", { frame })}
              />
            )}
            <label className="field" data-setting="zoom">
              <span className="field-label">
                {t("zoom")}
                <small>{t("percent", { value: Math.round(zoom * 100) })}</small>
              </span>
              <Slider
                min={cropLogo ? 1.15 : 1}
                max="2"
                step=".01"
                value={zoom}
                onChange={(e) => patch({ zoom: +e.target.value })}
              />
            </label>
            <label className="field" data-setting="pan">
              <span className="field-label">
                {t("pan")}
                <small>{t("percent", { value: edit.pan })}</small>
              </span>
              <Slider
                disabled={zoom === 1}
                min="0"
                max="100"
                value={edit.pan}
                onChange={(e) => patch({ pan: +e.target.value })}
              />
            </label>
          </>
        ),
      },
      logo: {
        step: 1,
        icon: ImageIcon,
        name: t("group.logo"),
        summary: logoOptions.find(([value]) => value === edit.logo)?.[1] ?? "",
        body: (
          <>
            <div className="field" data-setting="logoPosition">
              <span className="field-label">{t("logoPosition")}</span>
              <Dropdown
                label={t("logoPosition")}
                value={edit.logo}
                onChange={(logo) =>
                  patch({
                    logo,
                    logoPos:
                      defaults.logo && ["left", "right"].includes(logo)
                        ? logoCorner(logo)
                        : null,
                  })
                }
                options={logoOptions}
              />
            </div>
            <p className="helper">
              {row.unbranded
                ? edit.logo !== "off" && t("moveLogo")
                : cropLogo
                  ? t("removeLogo") + (edit.logo !== "off" ? t("moveLogo") : "")
                  : t("originalLogo")}
            </p>
            {positions.logo && logoMoved && (
              <button
                className="line-btn"
                data-setting="resetLogo"
                onClick={() => patch({ logoPos: null })}
              >
                <RotateCcw />
                {t("resetLogo")}
              </button>
            )}
          </>
        ),
        footer: (
          <DefaultRow
            setting="logoDefault"
            hint={t("logoDefaultHint")}
            disabled={!positions.logo || !settings.config}
            onSave={() => savePosition("logo")}
          />
        ),
      },
      titleStyle: edit.overlay &&
        style && {
          step: 2,
          icon: Palette,
          name: t("group.titleStyle"),
          summary:
            (designs[style.design]?.name[lang] || t("brand")) +
            (style.autoDesign ? " · " + t("aiShort") : ""),
          body: (
            <>
              <div className="field" data-setting="titleStyle">
                <span className="field-label">
                  {t("titleStyle")}
                  <small>
                    {designs[style.design]?.name[lang] || t("brand")}
                  </small>
                </span>
                <div className="designs" role="group" aria-label={t("styles")}>
                  {Object.entries(designs).map(([key, { name }]) => (
                    <button
                      key={key}
                      aria-pressed={key === style.design}
                      onClick={() =>
                        changeStyle({
                          design: key,
                          autoDesign: false,
                          ...(key === "frogius"
                            ? { color: "#5ad15e", autoColor: false }
                            : {}),
                        })
                      }
                    >
                      <img src={"/designs/" + key + ".png"} alt="" />
                      {name[lang] ?? name.en}
                    </button>
                  ))}
                </div>
              </div>
              <hr />
              <label className="toggle" data-setting="autoDesign">
                {t("autoDesign")}
                <input
                  type="checkbox"
                  checked={style.autoDesign}
                  onChange={(e) =>
                    changeStyle({ autoDesign: e.target.checked })
                  }
                />
              </label>
              <label className="toggle" data-setting="autoColor">
                {t("autoColor")}
                <input
                  type="checkbox"
                  checked={style.autoColor}
                  onChange={(e) => changeStyle({ autoColor: e.target.checked })}
                />
              </label>
              <label className="color-row" data-setting="accent">
                {t("accent")}
                <span>
                  <small>{style.color}</small>
                  <input
                    type="color"
                    value={style.color}
                    onChange={(e) =>
                      changeStyle({ color: e.target.value, autoColor: false })
                    }
                  />
                </span>
              </label>
              <p className="helper">{t("manualHint")}</p>
            </>
          ),
        },
      titleLayout: edit.overlay &&
        style && {
          step: 2,
          icon: LayoutTemplate,
          name: t("group.titleLayout"),
          summary: [
            { 25: t("top"), 50: t("middle"), 60: t("bottom") }[titleY] ??
              t("customPosition"),
            t("pixels", { value: style.size }),
            style.seconds
              ? t("fromStart", { seconds: style.seconds })
              : t("wholeClip"),
          ].join(" · "),
          body: (
            <>
              <LineSplit
                title={edit.title}
                split={style.split || 0}
                change={(split) => changeStyle({ split })}
              />
              <Seg
                setting="titlePosition"
                label={t("position")}
                value={titleY}
                options={[
                  [25, t("top")],
                  [50, t("middle")],
                  [60, t("bottom")],
                ]}
                onChange={(y) => changeStyle({ x: 50, y })}
              />
              <p className="helper">{t("dragTitle")}</p>
              <label className="field" data-setting="titleSize">
                <span className="field-label">
                  {t("size")}
                  <small>{t("pixels", { value: style.size })}</small>
                </span>
                {label?.fit && label.fit < style.size && (
                  <em className="hint">{t("titleFit", { fit: label.fit })}</em>
                )}
                <Slider
                  min={36}
                  max={112}
                  value={style.size}
                  onChange={(e) => changeStyle({ size: +e.target.value })}
                />
              </label>
              <Seg
                setting="displayTime"
                label={t("displayTime")}
                value={style.seconds ? "first" : "whole"}
                options={[
                  ["first", t("firstSeconds")],
                  ["whole", t("wholeClip")],
                ]}
                onChange={(v) =>
                  changeStyle({ seconds: v === "whole" ? 0 : 5 })
                }
              />
              {style.seconds > 0 && (
                <Dropdown
                  label={t("displayTime")}
                  value={style.seconds}
                  onChange={(seconds) => changeStyle({ seconds })}
                  options={[1, 2, 3, 4, 5, 6, 8, 10, 15].map((seconds) => [
                    seconds,
                    t("fromStart", { seconds }),
                  ])}
                />
              )}
            </>
          ),
          footer: (
            <DefaultRow
              setting="titleDefault"
              hint={t("titleDefaultHint")}
              disabled={!positions.title || !settings.config}
              onSave={() => savePosition("title")}
            />
          ),
        },
      captionLook: edit.subtitles &&
        edit.captionStyle && {
          step: 3,
          icon: Type,
          name: t("group.captionLook"),
          summary:
            t("font." + edit.captionStyle.font) +
            " · " +
            t("pixels", { value: edit.captionStyle.size }) +
            (edit.captionStyle.upper ? " · " + t("uppercase") : ""),
          body: (
            <>
              <CaptionStyle
                style={edit.captionStyle}
                patch={patch}
                notify={notify}
              />
              <div className="field" data-setting="captionPosition">
                <span className="field-label">{t("captionPosition")}</span>
                <button
                  className="line-btn"
                  disabled={
                    edit.captionY == null ||
                    edit.captionY === defaults.captions?.y
                  }
                  onClick={() => patch({ captionY: null })}
                >
                  <RotateCcw />
                  {t(defaults.captions ? "default" : "automatic")}
                </button>
              </div>
              <p className="helper">{t("captionHint")}</p>
            </>
          ),
          footer: (
            <DefaultRow
              setting="captionDefault"
              hint={t("captionDefaultHint")}
              disabled={!positions.captions || !settings.config}
              onSave={() => savePosition("captions")}
            />
          ),
        },
    };
  const stepGroups = {
    1: ["frame", "logo"],
    2: ["titleStyle", "titleLayout"],
    3: ["captionLook"],
  };
  const groupItems = (n) =>
    (stepGroups[n] ?? [])
      .filter((name) => groups?.[name])
      .map((name) => ({ id: name, ...groups[name] }));
  const shownGroup = group && groups?.[group]?.step === step ? group : null;
  const entries = OPTIONS.map((o) => {
    const crumb = [stepNames[o.step - 1], o.group && t("group." + o.group)]
      .filter(Boolean)
      .join(" › ");
    const name = t(o.labelKey);
    return {
      ...o,
      label: name,
      crumb,
      search: name + " " + o.kw + " " + crumb,
    };
  });
  // A group page closes with its step, its switch or its clip.
  useEffect(() => {
    if (group && !shownGroup) setGroup(null);
  }, [group, shownGroup]);
  useEffect(() => setGroup(null), [id]);
  function openGroup(name) {
    returnFocus.current = name;
    // the title pages show the title on the first frame, as the preview would
    if (groups[name].step === 2) {
      setPreview(false);
      player.current?.pause();
      seek(from);
    }
    setGroup(name);
  }
  function closeGroup() {
    setGroup(null);
    requestAnimationFrame(() =>
      document
        .querySelector(`.group-row[data-group="${returnFocus.current}"]`)
        ?.focus(),
    );
  }
  // Go to a searched setting; an unavailable group shows the switch that enables it instead.
  function pickOption(option) {
    const open = option.group && groups[option.group] ? option.group : null;
    setStep(option.step);
    if (open) openGroup(open);
    else setGroup(null);
    setTarget({
      id: option.id,
      fallback: open ? null : (GATES[option.group] ?? option.fallback),
    });
  }
  // Reveal the target: scroll it into view in its own panel, ring it and focus its control.
  useEffect(() => {
    if (!target) return;
    const frame = requestAnimationFrame(() => {
      const find = (id) => document.querySelector(`[data-setting="${id}"]`);
      const el = find(target.id) ?? find(target.fallback);
      if (!el) return;
      const box = el.closest(".group-body, fieldset.steps");
      if (box) {
        const outer = box.getBoundingClientRect();
        const inner = el.getBoundingClientRect();
        box.scrollTop +=
          inner.top - outer.top - (outer.height - inner.height) / 2;
      }
      el.classList.remove("setting-flash");
      void el.offsetWidth;
      el.classList.add("setting-flash");
      setTimeout(() => el.classList.remove("setting-flash"), 1600);
      const control = el.matches("input,select,textarea,button")
        ? el
        : (el.querySelector("[aria-pressed=true]") ??
          el.querySelector("input,select,textarea,button"));
      control?.focus({ preventScroll: true });
    });
    return () => cancelAnimationFrame(frame);
  }, [target]);
  const bodies = edit &&
    row && [
      <>
        <p className="helper">{t("cutHint")}</p>
        <div className="trim-fields">
          {["start", "end"].map((key) => (
            <div className="field" key={key} data-setting={key}>
              <span className="field-label">{t(key)}</span>
              <Seconds
                label={t("inSeconds", { label: t(key) })}
                value={edit[key]}
                onCommit={(v) => trimTo(key, v)}
              />
            </div>
          ))}
          <small>{t("trimShortcuts")}</small>
        </div>
        <GroupList items={groupItems(1)} onOpen={openGroup} />
      </>,
      <>
        <button
          className="ai ai-wide"
          data-setting="generateAll"
          onClick={() => action("ai")}
        >
          <Sparkles />
          {t("generateAll")}
        </button>
        <label className="field" data-setting="title">
          <span className="field-label">
            {t("title")}
            <small>
              {t("titleLength", { count: edit.title.length, limit: 56 })}
            </small>
          </span>
          <input
            maxLength={56}
            placeholder={t("addTitle")}
            value={edit.title}
            onChange={(e) =>
              patch({
                title: e.target.value,
                overlay: edit.title ? edit.overlay : true,
              })
            }
          />
        </label>
        <label className="field" data-setting="description">
          <span className="field-label">{t("description")}</span>
          <textarea
            maxLength={4000}
            placeholder={t("addDescription")}
            value={edit.description}
            onChange={(e) => patch({ description: e.target.value })}
          />
        </label>
        <label className="toggle" data-setting="overlay">
          {t("overlay")}
          <input
            type="checkbox"
            checked={edit.overlay}
            onChange={(e) => {
              if (e.target.checked) seek(from);
              patch({ overlay: e.target.checked });
            }}
          />
        </label>
        <GroupList items={groupItems(2)} onOpen={openGroup} />
      </>,
      <>
        <label className="toggle" data-setting="speech">
          <span>
            <Captions />
            {t("speech")}
          </span>
          <input
            type="checkbox"
            checked={edit.subtitles}
            onChange={(e) =>
              e.target.checked ? openCaptions() : patch({ subtitles: false })
            }
          />
        </label>
        {!edit.subtitles && <p className="helper">{t("speechHint")}</p>}
        {final && edit.subtitles && (
          <button className="line-btn" onClick={openCaptions}>
            {t("backToCaptions")}
          </button>
        )}
        {edit.subtitles && edit.captionStyle && (
          <>
            {modelHelp}
            {!final && captionError && (
              <div className="caption-error">
                {!modelError && <p role="alert">{captionError}</p>}
                <button
                  className="line-btn"
                  onClick={() => {
                    if (!words) setSpeech(null);
                    setRetry((n) => n + 1);
                  }}
                >
                  {t("retry")}
                </button>
              </div>
            )}
            <div className="field" data-setting="effect">
              <span className="field-label">{t("effect")}</span>
              <Dropdown
                label={t("effect")}
                value={edit.captionStyle.effect}
                onChange={(effect) =>
                  patch({ captionStyle: { ...edit.captionStyle, effect } })
                }
                options={effects}
              />
            </div>
            <button
              className="line-btn edit-captions"
              data-setting="editWords"
              onClick={openWords}
            >
              <Captions />
              {t("editWords")}
            </button>
            {!final && !words && !captionError && (
              <small role="status">{t("transcribing")}</small>
            )}
            {enabled && words?.length > 0 && !track && (
              <small role="status">{t("preparingCaptions")}</small>
            )}
            <GroupList items={groupItems(3)} onOpen={openGroup} />
          </>
        )}
      </>,
      <div className="publish">
        <section>
          <h3>{t("file")}</h3>
          <p>
            {t("fileInfo", { duration: clock(edit.end - edit.start) })}
            {ready && " · " + t("exported")}
          </p>
        </section>
        <section>
          <h3>{t("uploadHeading")}</h3>
          <div className="pair">
            <button
              className="soft"
              data-setting="youtubePrivate"
              disabled={!ready || !edit.title.trim()}
              onClick={() => action("upload")}
            >
              <Youtube />
              {t("youtubePrivate")}
            </button>
            <button
              className="soft"
              data-setting="tiktokManual"
              disabled={!ready}
              onClick={() => action("TikTok")}
            >
              <Upload />
              {t("tiktokManual")}
            </button>
          </div>
          <p className="helper">
            {ready
              ? t(
                  settings.youtube?.source === "opendeck"
                    ? "openDeckUpload"
                    : "uploadHint",
                )
              : t("exportHint")}
          </p>
        </section>
        <section>
          <h3>{t("optional")}</h3>
          <div className="pair">
            <button
              className="line-btn"
              data-setting="openStudio"
              disabled={!ready}
              onClick={() => action("YouTube")}
            >
              <ExternalLink />
              {t("openStudio")}
            </button>
            <button
              className="line-btn"
              data-setting="copyDescription"
              onClick={() => action("copy")}
            >
              <Copy />
              {t("copyDescription")}
            </button>
          </div>
        </section>
      </div>,
      <div className="publish published-step">
        <section>
          <h3>{t("markPublished")}</h3>
          <button
            className={
              "line-btn" +
              (publishedOn.length === CHANNEL_NAMES.length ? " on" : "")
            }
            data-setting="markPublished"
            aria-pressed={publishedOn.length === CHANNEL_NAMES.length}
            onClick={() => {
              const all = publishedOn.length !== CHANNEL_NAMES.length;
              action("published", {
                channels: Object.fromEntries(
                  CHANNEL_NAMES.map((c) => [c, all]),
                ),
              });
            }}
          >
            <CheckCheck />
            {t("publishedAll")}
          </button>
          <div className="pair publish-channels">
            {CHANNEL_NAMES.map((channel) => (
              <button
                key={channel}
                className={
                  "line-btn" + (row?.published?.[channel] ? " on" : "")
                }
                aria-pressed={!!row?.published?.[channel]}
                title={t("publishedOn", { channel })}
                aria-label={t("publishedOn", { channel })}
                onClick={() =>
                  action("published", {
                    channels: { [channel]: !row?.published?.[channel] },
                  })
                }
              >
                {row?.published?.[channel] ? (
                  <Check />
                ) : channel === "YouTube" ? (
                  <Youtube />
                ) : (
                  <Music2 />
                )}
                {channel}
              </button>
            ))}
          </div>
          <p className="helper">{t("publishedHint")}</p>
        </section>
      </div>,
    ];
  return (
    <>
      <header>
        <div className="brand">
          <img src={frog} alt="" />
          <span className="brand-frogius">Frogius</span>
          <span className="brand-gaming">Gaming</span>
          <span className="brand-clip">
            <span>{t("product").toUpperCase()}</span>
          </span>
        </div>
        <div className="status">
          {downloads.length > 0 && (
            <button
              className="model-progress"
              onClick={openModels}
              title={t("models")}
              aria-label={t("downloading", { progress })}
            >
              <Download />
              {t("percent", { value: progress })}
            </button>
          )}
        </div>
        <div className="head-actions">
          <button
            className="revert"
            title={t("revertHint")}
            disabled={!row || !!busy || !dirty}
            onClick={revert}
          >
            <Undo2 />
            {t("revert")}
          </button>
          <button
            className="line-btn"
            title={t("history")}
            disabled={!row}
            onClick={() => setHistoryOpen(true)}
          >
            <History />
            {t("historyShort")}
          </button>
          <button
            className="primary"
            title={t("saveHint")}
            disabled={!row || !!busy || !dirty}
            onClick={() => action("save")}
          >
            <Save />
            {t("save")}
          </button>
        </div>
      </header>
      <main inert={!!busy}>
        <aside>
          <div className="line rail-head">
            <h2>{t("library")}</h2>
            <small
              className="count"
              title={t("clipCount", { count: list.length })}
            >
              {shown.length} / {list.length}
            </small>
          </div>
          <div className="rail-tools">
            <label className="search">
              <Search />
              <input
                type="search"
                aria-label={t("search")}
                placeholder={t("search")}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </label>
            <Dropdown
              className="sort"
              icon={<ArrowDownUp />}
              display=""
              value={sort}
              onChange={(v) => {
                setSort(v);
                localStorage.setItem("sort", v);
              }}
              label={t("sort")}
              options={Object.keys(sorts).map((key) => [key, t("sort." + key)])}
            />
          </div>
          <div className="items">
            {shown.map((r) => (
              <div
                key={r.id}
                className={"entry " + (r.id === id ? "active" : "")}
              >
                <button
                  className={"item " + (r.id === id ? "active" : "")}
                  onClick={() => select(r)}
                >
                  <img src={r.thumb} alt="" />
                  <div>
                    <strong>{title(r)}</strong>
                    <span>
                      {date(r.date, locale)}
                      {(recordings[folderOf(r)] || 0) > 1 &&
                        t("recordingNumber", {
                          number: r.name.split(" ·").at(-1),
                        })}
                    </span>
                    <em>
                      {clock(r.initial.duration)} {r.export ? t("mp4") : ""}
                    </em>
                  </div>
                </button>
                <button
                  className="bare remove"
                  title={t("deleteClip")}
                  aria-label={t("deleteNamedClip", { name: title(r) })}
                  onClick={() => setDoomed(r)}
                >
                  <Trash2 />
                </button>
              </div>
            ))}
            {!shown.length && (
              <p>
                {loading
                  ? t("loading")
                  : list.length
                    ? t("noResults")
                    : t("noRecordings")}
              </p>
            )}
          </div>
          <div className="rail-foot">
            <small role="status">
              {searching
                ? t("searchResults", { count: filtered.length })
                : t("recentSummary", { count: shown.length })}
            </small>
            <div className="foot-links">
              <button
                className="text-btn"
                title={t("folderTitle", { folder })}
                onClick={() => action("folder")}
              >
                <FolderOpen />
                {t("clipsFolder")}
              </button>
              <button
                className="text-btn settings-button"
                aria-haspopup="dialog"
                onClick={() => settings.open("general")}
              >
                <Settings />
                {t("settings")}
              </button>
            </div>
          </div>
        </aside>
        {!row || !edit ? (
          <section className="empty">
            <Film />
            <h2>{loading ? t("loadingClips") : t("empty")}</h2>
          </section>
        ) : (
          <>
            <section className="center">
              <div className="line top">
                <span>
                  <MonitorPlay /> {final ? t("export") : t("preview")}{" "}
                  <em>{t("aspect")}</em>
                </span>
                {ready && (
                  <button
                    className="line-btn"
                    onClick={() => setPreview(!preview)}
                  >
                    {final ? t("showProject") : t("showExport")}
                  </button>
                )}
                <button
                  title={t("playOutside")}
                  className="bare"
                  onClick={() => action("play")}
                >
                  <ExternalLink />
                </button>
              </div>
              <div className="stage">
                <div className="frame" onClick={toggle}>
                  <video
                    key={id + !!final}
                    ref={player}

                    playsInline
                    muted={mute}
                    preload="auto"
                    poster={row.thumb}
                    src={media?.file === file ? media.url : undefined}
                    style={{
                      transform: final ? "none" : "scale(" + zoom + ")",
                      transformOrigin:
                        edit.pan + "% " + (cropLogo ? 100 : 50) + "%",
                    }}
                    onLoadedMetadata={() => {
                      if (step === 3 && wordsOpen && !final)
                        setFocusSpeech(true);
                      if (from > 0) seek(from);
                      else setPos(0);
                    }}
                    onPlay={() => setPlay(true)}
                    onPause={() => setPlay(false)}
                    onEnded={() => {
                      setPlay(false);
                      setPos(to);
                    }}
                    onTimeUpdate={(e) => {
                      if (e.target.seeking) return;
                      let t = e.target.currentTime;
                      setPos(
                        e.target.ended || t >= to ? to : Math.max(from, t),
                      );
                      if (t >= to && !e.target.paused) e.target.pause();
                    }}
                    onError={() => notify(t("videoFailed"), "error")}
                  />
                  {caption && (
                    <img
                      className="live-caption"
                      alt=""
                      title={t("dragCaptions")}
                      draggable={false}
                      src={caption.url}
                      onClick={(e) => e.stopPropagation()}
                      onPointerDown={(e) => {
                        e.currentTarget.setPointerCapture(e.pointerId);
                        setGuide("caption");
                        drag.current = {
                          startY: e.clientY,
                          y: captionY,
                          h: e.currentTarget.parentElement.clientHeight,
                        };
                      }}
                      onPointerMove={(e) => {
                        const d = drag.current;
                        if (
                          !d ||
                          !e.currentTarget.hasPointerCapture(e.pointerId)
                        )
                          return;
                        patch({
                          captionY: snap(
                            Math.min(
                              1770,
                              Math.max(
                                100,
                                Math.round(
                                  d.y + ((e.clientY - d.startY) * 1920) / d.h,
                                ),
                              ),
                            ),
                            960,
                            24,
                          ),
                        });
                      }}
                      onLostPointerCapture={() => {
                        drag.current = null;
                        setGuide(null);
                      }}
                      style={{
                        top: captionY / 19.2 + "%",
                        transform:
                          edit.captionStyle.effect === "pop"
                            ? "translateY(-50%) scale(" +
                              Math.min(
                                1,
                                0.9 + (pos - from - caption.start) / 0.9,
                              ) +
                              ")"
                            : "translateY(-50%)",
                      }}
                    />
                  )}
                  {!final && edit.logo !== "off" && (
                    <div
                      className={"logo" + (movableLogo ? "" : " burned")}
                      title={t("dragLogo")}
                      style={{
                        left: logoAt.x / 10.8 + "%",
                        top: logoAt.y / 19.2 + "%",
                      }}
                      onClick={(e) => e.stopPropagation()}
                      onPointerDown={(e) => {
                        const frame = e.currentTarget.parentElement;
                        e.currentTarget.setPointerCapture(e.pointerId);
                        setGuide("logo");
                        // the original logo is burned into the picture: grabbing
                        // it swaps in the movable logo (and crops the old one out)
                        if (!movableLogo)
                          patch({ logo: "left", logoPos: logoAt });
                        drag.current = {
                          startX: e.clientX,
                          startY: e.clientY,
                          x: logoAt.x,
                          y: logoAt.y,
                          w: frame.clientWidth,
                          h: frame.clientHeight,
                        };
                      }}
                      onPointerMove={(e) => {
                        const d = drag.current;
                        if (
                          !d ||
                          !e.currentTarget.hasPointerCapture(e.pointerId)
                        )
                          return;
                        const clamp = (n, max) =>
                          Math.min(max, Math.max(0, Math.round(n)));
                        patch({
                          logoPos: {
                            x: snap(
                              clamp(
                                d.x + ((e.clientX - d.startX) * 1080) / d.w,
                                1080 - LOGO_W,
                              ),
                              Math.round(LOGO_CENTRE),
                              16,
                            ),
                            y: clamp(
                              d.y + ((e.clientY - d.startY) * 1920) / d.h,
                              1920 - LOGO_H,
                            ),
                          },
                        });
                      }}
                      onLostPointerCapture={() => {
                        drag.current = null;
                        setGuide(null);
                      }}
                    >
                      <img src={frog} draggable={false} alt="" />
                      <img src={mark} draggable={false} alt="" />
                    </div>
                  )}
                  {!final &&
                    label &&
                    edit.overlay &&
                    (!style.seconds || pos < from + style.seconds) && (
                      <div
                        className="title-box"
                        style={{
                          width: label.width / 10.8 + "%",
                          left: style.x + "%",
                          top: style.y + "%",
                          transform:
                            "translate(-" + style.x + "%,-" + style.y + "%)",
                        }}
                        onClick={(e) => e.stopPropagation()}
                        onPointerDown={(e) => {
                          const el = e.currentTarget,
                            frame = el.parentElement;
                          el.setPointerCapture(e.pointerId);
                          setGuide("title");
                          drag.current = {
                            startX: e.clientX,
                            startY: e.clientY,
                            x: style.x,
                            y: style.y,
                            w: frame.clientWidth - el.clientWidth,
                            h: frame.clientHeight - el.clientHeight,
                          };
                        }}
                        onPointerMove={moveTitle}
                        onLostPointerCapture={() => {
                          drag.current = null;
                          setGuide(null);
                        }}
                      >
                        <img
                          className="title"
                          alt={edit.title}
                          draggable={false}
                          src={label.url}
                        />
                        {["nw", "ne", "sw", "se"].map((corner) => (
                          <span
                            key={corner}
                            className={"resize " + corner}
                            aria-hidden="true"
                            onPointerDown={(e) => {
                              e.stopPropagation();
                              const box =
                                e.currentTarget.parentElement.getBoundingClientRect();
                              const cx = box.left + box.width / 2,
                                cy = box.top + box.height / 2;
                              e.currentTarget.setPointerCapture(e.pointerId);
                              drag.current = {
                                resize: true,
                                cx,
                                cy,
                                d0: Math.max(
                                  8,
                                  Math.hypot(e.clientX - cx, e.clientY - cy),
                                ),
                                size: style.size,
                              };
                            }}
                            onPointerMove={resizeTitle}
                            onLostPointerCapture={() => {
                              drag.current = null;
                            }}
                          />
                        ))}
                      </div>
                    )}
                  {guide && (
                    <div className="guides" aria-hidden="true">
                      <div className="safe">
                        <span>{t("safeZone")}</span>
                      </div>
                      <i
                        className={
                          "v" +
                          (guide === "caption" ||
                          (guide === "title" && style.x === 50) ||
                          (guide === "logo" &&
                            logoAt.x === Math.round(LOGO_CENTRE))
                            ? " on"
                            : "")
                        }
                      />
                      <i
                        className={
                          "h" +
                          ((
                            guide === "title"
                              ? style.y === 50
                              : guide === "caption" && captionY === 960
                          )
                            ? " on"
                            : "")
                        }
                      />
                    </div>
                  )}
                </div>
              </div>
              <div className="controls">
                <button
                  className="play"
                  title={t("playPause")}
                  onClick={toggle}
                >
                  {play ? <Pause /> : <Play />}
                </button>
                <time>
                  {t("playTime", {
                    position: clock(Math.max(0, pos - from)),
                    duration: clock(to - from),
                  })}
                </time>
                <Slider
                  aria-label={t("playPosition")}
                  min={from}
                  max={to}
                  step="any"
                  value={pos}
                  onChange={(e) => seek(+e.target.value)}
                />
                <button
                  className="bare"
                  title={t("sound")}
                  onClick={() => setMute(!mute)}
                >
                  {mute ? <VolumeX /> : <Volume2 />}
                </button>
              </div>
              {!final && (
                <TrimTrack
                  duration={row.initial.duration}
                  start={edit.start}
                  end={edit.end}
                  pos={pos}
                  thumb={row.thumb}
                  onTrim={trimTo}
                  onSeek={(v) => {
                    player.current?.pause();
                    seek(v);
                  }}
                />
              )}
            </section>
            <article>
              <OptionSearch
                entries={entries}
                onPick={pickOption}
                inputRef={searchInput}
              />
              <div className="panel-stack">
                <fieldset
                  className="steps"
                  disabled={!!busy}
                  inert={!!shownGroup}
                >
                  <div
                    className="step-progress"
                    aria-label={t("stepOf", {
                      step,
                      total: stepNames.length,
                      name: stepNames[step - 1],
                    })}
                  >
                    <div className="bars">
                      {stepNames.map((name, i) => (
                        <i
                          key={name}
                          className={
                            i + 1 < step ? "done" : i + 1 === step ? "on" : ""
                          }
                        />
                      ))}
                    </div>
                    <small>
                      {t("stepOf", {
                        step,
                        total: stepNames.length,
                        name: stepNames[step - 1],
                      })}
                    </small>
                  </div>
                  {stepNames.map((name, i) => (
                    <section
                      key={name}
                      data-step={i + 1}
                      className={
                        "step " +
                        (step === i + 1 ? "open" : step > i + 1 ? "done" : "")
                      }
                    >
                      <button
                        className="step-head"
                        aria-expanded={step === i + 1}
                        onClick={() => setStep(i + 1)}
                      >
                        <span className="step-no">
                          {step > i + 1 ? <Check /> : i + 1}
                        </span>
                        <span className="step-name">
                          <strong>{name}</strong>
                          {step !== i + 1 && <small>{summaries[i]}</small>}
                        </span>
                        <ChevronDown className="chevron" aria-hidden="true" />
                      </button>
                      {step === i + 1 && (
                        <div className="step-body">{bodies[i]}</div>
                      )}
                    </section>
                  ))}
                </fieldset>
                {/* The last step has no next action, so no bar (and no line above it). */}
                {step < 5 && (
                  <div className="step-actions" inert={!!shownGroup}>
                    {step < 4 || ready ? (
                      <button
                        className="primary next"
                        onClick={() => setStep(step + 1)}
                      >
                        <span className="next-text">
                          <small>
                            {t("stepCount", {
                              step: step + 1,
                              total: stepNames.length,
                            })}
                          </small>
                          <span>
                            <em>{t("next")}</em> {stepNames[step]}
                          </span>
                        </span>
                        <span className="next-arrow">
                          <ArrowRight />
                        </span>
                      </button>
                    ) : (
                      <button
                        className="primary export"
                        disabled={!!busy}
                        onClick={() => action("export")}
                      >
                        <Download />
                        {t("exportMp4")}
                      </button>
                    )}
                  </div>
                )}
                {shownGroup && (
                  <GroupPage
                    key={shownGroup}
                    crumb={stepNames[step - 1]}
                    title={groups[shownGroup].name}
                    footer={groups[shownGroup].footer}
                    busy={busy}
                    onBack={closeGroup}
                  >
                    {groups[shownGroup].body}
                  </GroupPage>
                )}
              </div>
            </article>
          </>
        )}
      </main>
      <Modal
        open={historyOpen && !!row}
        title={t("history")}
        onClose={() => setHistoryOpen(false)}
      >
        {row && (
          <>
            <strong className="modal-subject">{title(row)}</strong>
            {row.history.length === 0 && <p>{t("historyHint")}</p>}
            {row.history.map((h, i) => (
              <div className="event" key={i}>
                <small>{h.date}</small>
                {h.label}
              </div>
            ))}
          </>
        )}
      </Modal>
      <Modal
        open={wordsOpen && !!edit?.subtitles && !final}
        title={t("editWords")}
        className="words-modal"
        onClose={() => setWordsOpen(false)}
      >
        {!wordsOpen ? null : !words ? (
          !captionError && <small role="status">{t("transcribing")}</small>
        ) : !words.some(
            (w) => w.end > from && w.start < to && w.end > w.start,
          ) ? (
          <small>{t("noWords")}</small>
        ) : (
          <section className="transcript">
            <small>{t("transcriptHint")}</small>
            <button
              className="line-btn delete-skipped"
              disabled={!skipped.length}
              onClick={() =>
                patch({
                  words: removeWords(
                    words,
                    new Set(skipped.map((w) => words.indexOf(w))),
                  ),
                })
              }
            >
              <Trash2 /> {t("deleteSkipped", { count: skipped.length })}
            </button>
            {wordList}
          </section>
        )}
        <button
          className="primary modal-done"
          onClick={() => setWordsOpen(false)}
        >
          {t("done")}
        </button>
      </Modal>
      <dialog
        ref={confirm}
        aria-label={t("deleteQuestion")}
        className="confirm"
        onClose={() => setDoomed(null)}
      >
        {doomed && (
          <>
            <TriangleAlert />
            <h2>{t("deleteQuestion")}</h2>
            <div className="victim">
              <img src={doomed.thumb} alt="" />
              <div>
                <strong>{title(doomed)}</strong>
                <span>
                  {t("clipDetails", {
                    date: date(doomed.date, locale),
                    duration: clock(doomed.initial.duration),
                  })}
                </span>
              </div>
            </div>
            <p>
              {t("deleteHint")}
              {doomed.id === id && dirty && t("loseChanges")}
            </p>
            <div className="line">
              <button autoFocus onClick={() => setDoomed(null)}>
                {t("cancel")}
              </button>
              <button className="danger" onClick={() => remove(doomed)}>
                <Trash2 />
                {t("moveTrash")}
              </button>
            </div>
          </>
        )}
      </dialog>
      {settings.section ? (
        <SettingsPanel
          settings={settings}
          positions={positions}
          savePosition={savePosition}
          saveAllDefaults={saveAllDefaults}
          languages={languages}
          chooseFolder={chooseFolder}
          busy={busy}
        >
          {notifications}
        </SettingsPanel>
      ) : (
        notifications
      )}
    </>
  );
}
createRoot(document.getElementById("root")).render(
  <LanguageProvider>
    <App />
  </LanguageProvider>,
);
