"""Apply an optional session identity extension to a disposable Reviewer copy."""


def apply_identity(destination):
    if (not destination.name.startswith("tauri-proof-")
            or destination.parent.name != ".phase01-runtime"):
        raise ValueError("Session identity overlay requires a disposable staging directory")

    def replace(source, old, new):
        if source.count(old) != 1:
            raise ValueError("Unexpected Reviewer layout for session identity overlay")
        return source.replace(old, new)

    rust = destination / "src-tauri" / "src" / "lib.rs"
    model = destination / "src" / "app" / "model.ts"
    export = destination / "src" / "app" / "export.ts"
    ipc = destination / "src" / "app" / "tauri.ts"
    app = destination / "src" / "app" / "app.ts"
    changes = {path: path.read_text(encoding="utf-8") for path in (rust, model, export, ipc, app)}
    for name in ("ExportSessionV1", "SessionApiSuccess"):
        changes[rust] = replace(changes[rust], f"  struct {name} {{\n",
                                f"  struct {name} {{\n"
                                '    #[serde(default, skip_serializing_if = "Option::is_none")]\n'
                                "    session_no: Option<i32>,\n")
    optional_field = "  threadId?: string | null\n"
    changes[model] = replace(changes[model], optional_field, optional_field + "  sessionNo?: number | null\n")
    changes[model] += """
export function normalizeSessionNo(value: unknown): number | null {
  return typeof value === 'number' && Number.isInteger(value) && value > 0 && value <= 2147483647
    ? value
    : null
}
"""
    changes[export] = replace(changes[export], optional_field, optional_field + "  sessionNo?: number\n")
    changes[export] = "import { normalizeSessionNo } from './model'\n" + changes[export]
    changes[export] = replace(
        changes[export], "  const includeXml = Boolean(opts?.includeXml)",
        "  const sessionNo = normalizeSessionNo(state.session?.sessionNo)\n"
        "  const includeXml = Boolean(opts?.includeXml)",
    )
    changes[export] = replace(
        changes[export], "          threadId: state.session.threadId ?? null,",
        "          threadId: state.session.threadId ?? null,\n"
        "          ...(sessionNo === null ? {} : { sessionNo }),",
    )
    changes[ipc] = replace(changes[ipc], "export interface SessionApiSuccess {\n",
                           "export interface SessionApiSuccess {\n  sessionNo?: number\n")
    changes[app] = replace(changes[app], "import { APP_VERSION, type AppState, type QueueItem }",
                           "import { APP_VERSION, normalizeSessionNo, type AppState, type QueueItem }")
    for anchor, value, indent in (
        ("collectedAt: typeof sessionObj?.collectedAt", "sessionObj?.sessionNo", "              "),
        ("collectedAt: typeof obj?.collectedAt", "obj?.sessionNo", "              "),
        ("collectedAt: data.collectedAt,", "data.sessionNo", "        "),
    ):
        changes[app] = replace(changes[app], indent + anchor,
                               f"{indent}sessionNo: normalizeSessionNo({value}),\n{indent}{anchor}")
    for path, source in changes.items():
        path.write_text(source, encoding="utf-8")
