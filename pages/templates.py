"""Template Builder — staged form, JSON import/export, local templates."""
import json

import pandas as pd
import streamlit as st

from modules.config import MAX_QUESTIONS
from modules.template_builder import TemplateBuilder, ExamTemplate
from modules.storage import StorageManager
from modules import shell

builder = TemplateBuilder()
storage = StorageManager()

_FORM_WIDGET_KEYS = ("tmpl_title_in", "tmpl_instr_in", "tmpl_nq_in", "tmpl_no_in")


def _template_to_dict(t: ExamTemplate) -> dict:
    return {
        "id": t.id, "title": t.title, "num_questions": t.num_questions,
        "num_options": t.num_options, "option_labels": t.option_labels,
        "answer_key": t.answer_key, "instructions": t.instructions,
        "created_at": t.created_at, "schema_version": t.schema_version,
    }


def _norm_key(ak: dict, nq: int, labels: list) -> dict:
    out = {}
    for q in range(1, nq + 1):
        value = (ak or {}).get(str(q), labels[0])
        out[str(q)] = value if value in labels else labels[0]
    return out


def _bump_editor() -> None:
    st.session_state["_ak_editor_ver"] = int(st.session_state.get("_ak_editor_ver", 0)) + 1


def _sync_form_widgets() -> None:
    """Force fresh form widgets when a template is loaded/activated."""
    force = st.session_state.pop("_tmpl_force_sync", False)
    curr = st.session_state.get("current_template")
    curr_id = curr.get("id") if isinstance(curr, dict) else None

    if force or (curr_id is not None and st.session_state.get("_tmpl_synced_id") != curr_id):
        st.session_state["_tmpl_form_ver"] = int(st.session_state.get("_tmpl_form_ver", 0)) + 1
        _bump_editor()
        st.session_state["_tmpl_synced_id"] = curr_id


def show():
    _sync_form_widgets()

    st.header("Template")
    st.caption("Susun template ujian: identitas, jumlah soal, lalu kunci jawaban.")

    active = st.session_state.get("current_template")
    if isinstance(active, dict) and active.get("title"):
        st.caption(
            f"Template aktif saat ini: **{active['title']}** "
            f"({active.get('num_questions', 0)} soal · {active.get('num_options', 0)} opsi)"
        )

    tab_new, tab_import, tab_saved = st.tabs(
        ["Buat Template", "Impor JSON", "Template Tersimpan"]
    )

    with tab_new:
        st.subheader("Buat template")
        t_identity, t_count, t_key, t_preview = st.tabs(
            ["1. Identitas", "2. Soal & Opsi", "3. Kunci Jawaban", "4. Preview"]
        )

        with t_identity:
            title = st.text_input(
                "Judul ujian", value=st.session_state.get("tmpl_title", ""),
                placeholder="Contoh: UAS Matematika Semester 1", key="tmpl_title_in",
            )
            instructions = st.text_area(
                "Instruksi (opsional)",
                value=st.session_state.get(
                    "tmpl_instr",
                    "Gunakan pensil 2B. Isi bulatan sepenuhnya. Hapus bersih jika ingin mengubah jawaban.",
                ),
                height=90, key="tmpl_instr_in",
            )

        with t_count:
            num_questions = int(st.number_input(
                "Jumlah soal", min_value=1, max_value=MAX_QUESTIONS,
                value=int(st.session_state.get("tmpl_num_q", 20)), step=1, key="tmpl_nq_in",
            ))
            st.caption(f"Maksimal {MAX_QUESTIONS} soal per lembar.")
            num_options = int(st.number_input(
                "Jumlah opsi", min_value=2, max_value=5,
                value=int(st.session_state.get("tmpl_num_opt", 5)), step=1, key="tmpl_no_in",
            ))
        option_labels = list("ABCDE")[:num_options]
        st.caption(f"Opsi: {', '.join(option_labels)}")

        cfg = f"{num_questions}|{num_options}"
        if st.session_state.get("tmpl_cfg") != cfg:
            st.session_state["tmpl_answer_key"] = _norm_key(
                st.session_state.get("tmpl_answer_key", {}), num_questions, option_labels
            )
            st.session_state["tmpl_cfg"] = cfg
            _bump_editor()

        st.session_state.update({
            "tmpl_title": title, "tmpl_instr": instructions,
            "tmpl_num_q": num_questions, "tmpl_num_opt": num_options,
        })
        ak = _norm_key(st.session_state.get("tmpl_answer_key", {}), num_questions, option_labels)

        with t_key:
            b1, b2 = st.columns([1, 1])
            with b1:
                fill_v = st.selectbox("Isi semua dengan", option_labels, key="fill_all_v")
            with b2:
                if st.button("Terapkan ke semua", width="stretch", key="apply_all_ak"):
                    st.session_state["tmpl_answer_key"] = {
                        str(q): fill_v for q in range(1, num_questions + 1)
                    }
                    _bump_editor()
                    shell.flash(
                        f"Seluruh kunci jawaban ({num_questions} soal) diatur ke '{fill_v}'.",
                        kind="info",
                    )
                    st.rerun()
            st.caption("Ubah jawaban per soal pada grid berikut.")

            df = pd.DataFrame({
                "No": list(range(1, num_questions + 1)),
                "Jawaban Benar": [ak[str(q)] for q in range(1, num_questions + 1)],
            })
            editor_ver = int(st.session_state.get("_ak_editor_ver", 0))
            edited = st.data_editor(
                df, width="stretch", hide_index=True,
                height=min(420, 48 + 35 * min(num_questions, 12)),
                column_config={
                    "No": st.column_config.NumberColumn("No", disabled=True, width="small"),
                    "Jawaban Benar": st.column_config.SelectboxColumn(
                        "Jawaban Benar", options=option_labels, required=True, width="medium"
                    ),
                },
                key=f"ak_editor_{editor_ver}",
            )
            for _, row in edited.iterrows():
                ak[str(int(row["No"]))] = row["Jawaban Benar"]
            st.session_state["tmpl_answer_key"] = ak

        with t_preview:
            preview = " ".join(f"{q}:{ak.get(str(q), '-')}" for q in range(1, min(num_questions, 30) + 1))
            safe_title = str(title).replace("<", "&lt;").replace(">", "&gt;") or "Tanpa judul"
            st.markdown(
                f"""
                <div class="omr-panel">
                  <b>{safe_title}</b><br>
                  <span class="omr-muted">{num_questions} soal · {num_options} opsi ({', '.join(option_labels)})</span>
                  <p class="omr-mono" style="font-size:14px; margin-top:12px;">{preview}</p>
                  <span class="omr-muted">Kunci jawaban (&lt; 30 soal ditampilkan)</span>
                </div>
                """,
                unsafe_allow_html=True,
            )

        errors = []
        if not title.strip():
            errors.append("Judul ujian wajib diisi.")
        missing = [q for q in range(1, num_questions + 1) if ak.get(str(q)) not in option_labels]
        if missing:
            errors.append(f"Kunci jawaban belum lengkap: {len(missing)} soal.")
        for err in errors:
            st.warning(err)

        a1, a2, a3 = st.columns(3)
        with a1:
            if st.button("Simpan & Aktifkan", type="primary", width="stretch", disabled=bool(errors), key="btn_save_tmpl"):
                _save(title, num_questions, num_options, instructions, ak)
        with a2:
            if st.button("Muat Template Default", width="stretch", key="btn_load_def"):
                _load_default()
        with a3:
            export_obj = {
                "schema_version": "1.0", "title": title.strip() or "Template",
                "num_questions": num_questions, "num_options": num_options,
                "option_labels": option_labels, "answer_key": ak, "instructions": instructions,
            }
            st.download_button(
                "Ekspor JSON", data=json.dumps(export_obj, indent=2, ensure_ascii=False).encode("utf-8"),
                file_name=f"template_{(title.strip() or 'preview').replace(' ', '_')[:30]}.json",
                mime="application/json", width="stretch",
            )

    with tab_import:
        st.subheader("Impor template dari JSON")
        up = st.file_uploader("Pilih file .json", type=["json"], key="tmpl_up")
        if up:
            try:
                obj = builder.import_from_dict(json.loads(up.read().decode("utf-8")))
                valid, errors = builder.validate_template(obj)
                if not valid:
                    st.error("Template tidak valid:")
                    for err in errors:
                        st.write(f"- {err}")
                else:
                    st.success(f"Valid: {obj.title} — {obj.num_questions} soal, {obj.num_options} opsi")
                    with st.expander("Pratinjau kunci jawaban"):
                        cols = st.columns(5)
                        for i, (q, a) in enumerate(sorted(obj.answer_key.items(), key=lambda x: int(x[0]))):
                            cols[i % 5].write(f"**{q}.** {a}")
                    if st.button("Aktifkan & Simpan", type="primary", key="imp_act_save"):
                        shell.activate_template(obj)
                        builder.export_to_json(obj)
                        st.session_state["_tmpl_force_sync"] = True
                        shell.flash(
                            f"Template '{obj.title}' berhasil diimpor dan diaktifkan.",
                            kind="success",
                            banner=True,
                        )
                        st.rerun()
            except Exception as exc:
                st.error(f"Gagal impor: {exc}")

    with tab_saved:
        st.subheader("Template tersimpan")
        items = builder.list_templates()
        if not items:
            st.info("Belum ada template tersimpan.")
            if st.button("Muat Template Default", key="def_saved"):
                _load_default()
            return
        for item in items:
            with st.expander(f"{item['title']} · {item['num_questions']} soal · {item['num_options']} opsi"):
                st.caption(f"ID: {item['id']}")
                c1, c2, c3 = st.columns(3)
                with c1:
                    if st.button("Aktifkan", key=f"act_{item['id']}", width="stretch"):
                        try:
                            obj = builder.import_from_json(item["filepath"])
                            shell.activate_template(obj)
                            st.session_state["_tmpl_force_sync"] = True
                            shell.flash(
                                f"Template '{obj.title}' berhasil diaktifkan.",
                                kind="success",
                                banner=True,
                            )
                            st.rerun()
                        except Exception as exc:
                            st.error(f"Gagal: {exc}")
                with c2:
                    try:
                        with open(item["filepath"], encoding="utf-8") as f:
                            raw = f.read()
                        st.download_button(
                            "Unduh", data=raw.encode("utf-8"), file_name=f"{item['id']}.json",
                            mime="application/json", key=f"dl_{item['id']}", width="stretch",
                        )
                    except Exception:
                        st.caption("File tidak dapat dibaca.")
                with c3:
                    if st.button("Hapus", key=f"del_{item['id']}", width="stretch"):
                        try:
                            storage.delete_template(item["filepath"])
                            if (st.session_state.get("current_template") or {}).get("id") == item["id"]:
                                st.session_state["current_template"] = None
                                st.session_state.pop("_tmpl_synced_id", None)
                            shell.flash(
                                f"Template '{item['title']}' berhasil dihapus.",
                                kind="info",
                                icon="🗑️",
                            )
                            st.rerun()
                        except Exception as exc:
                            st.error(f"Gagal menghapus: {exc}")


def _save(title, nq, no, instr, ak):
    try:
        obj = builder.create_template(title.strip(), nq, no, instr)
        obj = builder.set_answer_key(obj, ak)
        valid, errs = builder.validate_template(obj)
        if not valid:
            st.error("Template tidak valid:")
            for err in errs:
                st.write(f"- {err}")
            return
        builder.export_to_json(obj)
        shell.activate_template(obj)
        st.session_state["_tmpl_force_sync"] = True
        shell.flash(
            f"Template '{obj.title}' berhasil disimpan dan diaktifkan.",
            kind="success",
            banner=True,
        )
        st.rerun()
    except Exception as exc:
        st.error(f"Gagal menyimpan: {exc}")


def _load_default():
    try:
        obj = builder.get_default_template()
        builder.export_to_json(obj)
        shell.activate_template(obj)
        st.session_state["_tmpl_force_sync"] = True
        shell.flash(
            f"Template '{obj.title}' berhasil dimuat dan diaktifkan ({obj.num_questions} soal, {obj.num_options} opsi).",
            kind="success",
            banner=True,
        )
        st.rerun()
    except Exception as exc:
        st.error(f"Gagal memuat default: {exc}")


if __name__ == "__main__":
    shell.run_page("templates", show)