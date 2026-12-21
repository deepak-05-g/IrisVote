import type { OfficerWorkspaceSession as Session } from "../components/OfficerAccess";

export function generateId() {
  const bytes = window.crypto.getRandomValues(new Uint8Array(3));
  return "IV-" + Array.from(bytes, (value) => value.toString(16).padStart(2, "0")).join("").toUpperCase();
}

export function showRecord(view: Session["view"], id: string) {
  view.set("registration-picker", { search: id, registrationId: "", cursors: [] });
}
export function showAlert(view: Session["view"], id: number) {
  view.set("queue", { statusFilter: "ALL", sortBy: "newest", cursors: [], search: String(id), eye: "", currentOnly: false });
}
