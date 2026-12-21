import type { DefaultFormatPreference } from "../types/media";

const FORMAT_PREFERENCE_KEY = "downly.defaultFormatPreference";
export const LIBRARY_UPDATED_EVENT = "downly:library-updated";
export const FORMAT_PREFERENCE_EVENT = "downly:format-preference-updated";

const VALID_PREFERENCES: DefaultFormatPreference[] = ["best", "audio", "smallest"];

export function getDefaultFormatPreference(): DefaultFormatPreference {
  try {
    const saved = window.localStorage.getItem(FORMAT_PREFERENCE_KEY);
    if (saved && (VALID_PREFERENCES as string[]).includes(saved)) {
      return saved as DefaultFormatPreference;
    }
  } catch {
    // localStorage can be unavailable in privacy-restricted contexts.
  }
  return "best";
}

export function setDefaultFormatPreference(preference: DefaultFormatPreference): void {
  try {
    window.localStorage.setItem(FORMAT_PREFERENCE_KEY, preference);
  } catch {
    // Ignore storage write failures; the UI state still reflects the choice.
  }
  try {
    window.dispatchEvent(new CustomEvent(FORMAT_PREFERENCE_EVENT, { detail: preference }));
  } catch {
    // CustomEvent is unavailable only in very old/limited environments.
  }
}

export function notifyLibraryUpdated(): void {
  try {
    window.dispatchEvent(new Event(LIBRARY_UPDATED_EVENT));
  } catch {
    // Best-effort refresh notification.
  }
}
