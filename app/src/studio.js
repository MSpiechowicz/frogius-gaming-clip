import { invoke } from "@tauri-apps/api/core";
import en from "../../engine/locales/en.json";
import pl from "../../engine/locales/pl.json";

export const call = (op, data = {}) =>
  invoke("studio", { request: { op, ...data } });

// The shell rejects with the worker's translated string, without an error code.
// Keep the original model name when the user switches languages after an error.
export function missingModel(message, lang) {
  if (!message) return null;
  const target = lang === "pl" ? pl : en;
  for (const { model_missing, llama_hint } of [en, pl]) {
    if (message === llama_hint) return target.llama_hint;
    const [before, after] = model_missing.split("{name}");
    if (message.startsWith(before) && message.endsWith(after)) {
      const name = message.slice(before.length, -after.length);
      return target.model_missing.replace("{name}", name);
    }
  }
  return null;
}
