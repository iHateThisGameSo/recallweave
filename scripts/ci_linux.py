"""Verify the source, two Debian builds, package bytes, and extracted offline execution."""
import argparse
import configparser
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest


# Review inventory changes together with the test coverage they replace.
REQUIRED_TESTS = frozenset((
    "test_accounts.AccountTests.test_persist_selectors_and_validate_before_changing_profile",
    "test_audio.AudioTests.test_spoken_introduction_is_attachment_data_not_user_identity",
    "test_audio.AudioTests.test_worker_timeout_decode_and_speech_errors_do_not_retry",
    "test_orchestrator.OrchestrationTests.test_audio_only_auto_returns_exact_local_transcript_without_external_dispatch",
    "test_orchestrator.OrchestrationTests.test_identity_question_does_not_inherit_guest_citation_or_chat_history",
    "test_identity_retrieval.IdentityRetrievalTests.test_turn_wide_opt_out_excludes_facts_and_suggestions",
    "test_attachments.AttachmentTests.test_docx_extracts_body_paragraphs_and_tables_only",
    "test_attachments.AttachmentTests.test_docx_limits_and_forbidden_doctype",
    "test_attachments.AttachmentTests.test_missing_pdf_utility_fails_explicitly",
    "test_attachments.AttachmentTests.test_pdf_text_or_known_missing_dependency",
    "test_attachments.AttachmentTests.test_plain_text_bounds_and_regular_files",
    "test_boundary_memory.ScopedTest.test_correction_without_id_resolves_only_one_unequivocal_current_subject",
    "test_boundary_memory.ScopedTest.test_credentials_not_indexed_persisted_or_added_as_suggestions",
    "test_boundary_memory.ScopedTest.test_grounding_provenance_retries_and_unconfirmed_suggestions",
    "test_boundary_memory.ScopedTest.test_plain_unicode_is_preserved_even_next_to_a_replacement",
    "test_boundary_memory.ScopedTest.test_private_correction_keeps_versions_local_after_restart",
    "test_boundary_memory.ScopedTest.test_scope_restart_and_only_emitted_aliases_rehydrate",
    "test_boundary_memory.ScopedTest.test_tiers_visible_context_policy_and_destination_authorization",
    "test_boundary_memory.ScopedTest.test_turn_binding_is_atomic_and_cancellation_prevents_binding",
    "test_chats.ChatTests.test_dispatch_whitelists_provider_options_and_keeps_local_metadata_local",
    "test_chats.ChatTests.test_migration_preserves_turns_sources_order_status_and_project_scope",
    "test_chats.ChatTests.test_retry_binds_the_chat_model_and_effort",
    "test_chats.ChatTests.test_separate_chats_share_project_evidence_but_never_other_project_turns",
    "test_google_policy.GooglePolicyTests.test_upgraded_profile_preserves_other_services_and_ignores_old_selectors",
    "test_google_policy.GooglePolicyTests.test_stale_manual_routes_are_rejected_before_any_dispatch",
    "test_google_policy.GooglePolicyTests.test_saved_auto_champions_and_contenders_cannot_reactivate_disabled_routes",
    "test_google_policy.GooglePolicyTests.test_stale_draft_excerpts_stay_on_device",
    "test_agy_session.AntigravityTests.test_discovery_accepts_only_one_item_from_native_denied_reads",
    "test_agy_session.AntigravityTests.test_proxy_never_grants_bulk_or_other_item_secrets",
    "test_agy_session.AntigravityTests.test_desktop_discovery_only_checks_local_metadata",
    "test_agy_session.AntigravityTests.test_account_selector_tracks_single_credential_generation",
    "test_agy_session.AntigravityTests.test_exact_model_and_effort_required_before_briefing",
    "test_agy_session.AntigravityTests.test_worker_rejects_tool_events_and_rerouted_models",
    "test_agy_session.AntigravityTests.test_changed_account_blocks_before_authenticated_client_or_prompt",
    "test_explicit_preferences.PreferenceTests.test_grounded_incidental_preference_in_either_language",
    "test_explicit_preferences.PreferenceTests.test_scope_exact_value_uncertainty_and_authorship",
    "test_draft_handoff.DraftHandoffTests.test_full_text_is_reprojected_with_fresh_alias_and_source_restriction",
    "test_draft_handoff.DraftHandoffTests.test_unrelated_chat_and_offline_turns_cannot_be_selected",
    "test_draft_handoff.DraftHandoffTests.test_oversize_handoff_does_not_send_a_fragment",
    "test_agy_session.AntigravityTests.test_application_search_must_match_only_the_native_candidate",
    "test_agy_session.AntigravityTests.test_verified_executable_is_immutable_across_replacement_and_in_place_updates",
    "test_connections.ConnectionTests.test_legacy_google_probes_cannot_dispatch",
    "test_connections.ConnectionTests.test_jev_answer_must_be_typed_and_match_the_fictional_case",
    "test_connections.ConnectionTests.test_ollama_discovery_uses_only_the_installed_allowlisted_models",
    "test_connections.ConnectionTests.test_profile_upgrade_retains_an_explicit_opt_out",
    "test_connections.ConnectionTests.test_status_does_not_call_a_service",
    "test_connections.ConnectionTests.test_unconfigured_probe_makes_no_external_call",
    "test_handoff.HandoffTests.test_resolve_saved_citation_after_two_corrections",
    "test_handoff.HandoffTests.test_visibility_applied_before_recall_limit_and_unfinished_drafts_omitted",
    "test_model_options.ModelOptionsTests.test_history_and_attachment_privacy_survives_serialization",
    "test_model_options.ModelOptionsTests.test_history_masks_each_full_field_before_excerpting",
    "test_model_options.ModelOptionsTests.test_invalid_pairs_are_rejected_before_transport",
    "test_model_options.ModelOptionsTests.test_local_attachment_is_an_excerpt_and_external_text_is_bounded",
    "test_model_options.ModelOptionsTests.test_manual_request_rejects_an_unconfirmed_account_result_without_retry",
    "test_model_options.ModelOptionsTests.test_openai_project_and_broker_send_provider_fields",
    "test_model_options.ModelOptionsTests.test_packet_preserves_reviewed_text_and_records_selection",
    "test_model_roles.ModelRoleTests.test_custom_task_preference_reaches_planner_and_can_select_contender",
    "test_model_roles.ModelRoleTests.test_defaults_match_catalog_and_route_remains_stable_after_override",
    "test_model_roles.ModelRoleTests.test_disabled_models_and_destinations_omitted_from_planner",
    "test_model_roles.ModelRoleTests.test_malformed_and_unsupported_roles_fail_closed",
    "test_model_roles.ModelRoleTests.test_preference_validated_and_optional",
    "test_model_roles.ModelRoleTests.test_system_one_uses_allowed_destination_champion",
    "test_codex_session.CodexSessionTests.test_changed_thread_preflight_blocks_all_model_calls",
    "test_codex_session.CodexSessionTests.test_commentary_and_partial_answers_are_not_returned_or_replayed",
    "test_codex_session.CodexSessionTests.test_different_workspace_same_email_stops_before_prompt",
    "test_codex_session.CodexSessionTests.test_exact_model_and_environment_before_single_turn",
    "test_codex_session.CodexSessionTests.test_identity_requires_official_chatgpt_workspace",
    "test_codex_session.CodexSessionTests.test_reject_unknown_model_and_oversized_text_before_startup",
    "test_codex_session.IsolationTests.test_bounded_timeout_reaps_unresponsive_process",
    "test_codex_session.IsolationTests.test_only_required_files_are_mounted_and_no_cli_secrets_or_user_config",
    "test_codex_session.IsolationTests.test_rpc_rejects_server_requests_external_tools_and_model_reroutes",
    "test_subscription_routing.SubscriptionRoutingTests.test_codex_refusal_cannot_call_the_metered_api",
    "test_subscription_routing.SubscriptionRoutingTests.test_login_change_does_not_unlock_paid_or_different_account",
    "test_subscription_routing.SubscriptionRoutingTests.test_manual_automatic_model_uses_project_champion",
    "test_subscription_routing.SubscriptionRoutingTests.test_only_approved_subscription_replaces_api",
    "test_subscription_routing.SubscriptionRoutingTests.test_preference_rejects_a_credential",
    "test_orchestrator.OrchestrationTests.test_auto_cannot_choose_unapproved_route_and_offline_rejects_manual_remote",
    "test_orchestrator.OrchestrationTests.test_explicit_restrictions_override_missing_or_free_classification",
    "test_orchestrator.OrchestrationTests.test_external_history_uses_only_previously_dispatched_views",
    "test_orchestrator.OrchestrationTests.test_failed_planner_never_calls_a_responder",
    "test_orchestrator.OrchestrationTests.test_incomplete_manual_plan_blocks_remote_dispatch",
    "test_orchestrator.OrchestrationTests.test_incremental_rendering_never_emits_partial_issued_aliases",
    "test_orchestrator.OrchestrationTests.test_unexplained_local_label_is_reversible_but_never_exposes_original",
    "test_orchestrator.OrchestrationTests.test_new_restriction_revokes_a_previously_issued_alias",
    "test_orchestrator.OrchestrationTests.test_local_planner_cannot_change_manual_model_or_release_unissued_alias",
    "test_providers.HandoffTests.test_absent_authorization_and_unknown_privacy_fail_closed",
    "test_providers.HandoffTests.test_broker_refusals_fail_closed",
    "test_providers.HandoffTests.test_cloud_transport_receives_only_reviewed_text_at_fixed_host",
    "test_providers.HandoffTests.test_curl_declines_redirect_without_resubmission",
    "test_providers.HandoffTests.test_explicit_private_rows_stay_local",
    "test_providers.HandoffTests.test_multiple_auto_destinations_require_chat_planner",
    "test_providers.HandoffTests.test_malformed_config_cannot_redirect",
    "test_providers.HandoffTests.test_modes_and_auto",
    "test_providers.HandoffTests.test_offline_executes_without_processes",
    "test_providers.HandoffTests.test_optional_model_and_declared_detection_limits",
    "test_providers.HandoffTests.test_private_value_in_task_and_public_source_is_removed",
    "test_providers.HandoffTests.test_reviewed_text_exact_and_contact_rules",
    "test_recall_evaluation.RecallEvaluationTest.test_top_result_matches_corrected_value_and_source",
    "test_runtime.RuntimeTests.test_abrupt_exit_reopens_pending_turn_without_replay",
    "test_runtime.RuntimeTests.test_offline_worker_and_children_cannot_open_sockets",
    "test_runtime.RuntimeTests.test_worker_death_stops_helper_before_settling_turn",
    "test_store.StoreTest.test_concurrent_writers_cannot_branch_a_decision",
    "test_store.StoreTest.test_private_history_and_transitive_draft_links",
    "test_store.StoreTest.test_project_scope_homonyms_and_historical_source",
    "test_store.StoreTest.test_repeat_and_conflicting_corrections",
    "test_model_roles.ModelRoleTests.test_missing_policy_stops_before_model_or_dispatch",
    "test_system_one.SystemOneTests.test_only_closed_categories_and_ids_cross_boundary",
    "test_system_one.SystemOneTests.test_unknown_delivery_is_not_replayed_and_diagnostics_omit_payload",
    "test_identity_retrieval.IdentityRetrievalTests.test_bilingual_questions_return_only_the_authors_sourced_name",
    "test_identity_retrieval.IdentityRetrievalTests.test_current_version_project_privacy_and_conflicting_identities",
    "test_self_introduction.SelfIntroductionTests.test_compound_request_survives_restart_without_history",
    "test_self_introduction.SelfIntroductionTests.test_literal_candidate_uses_only_unambiguous_first_person_words",
    "test_store.StoreTest.test_search_noise_and_result_limit",
    "test_store.StoreTest.test_stale_turns_follow_selected_dependencies",
    "test_store.StoreTest.test_turn_retry_and_terminal_transitions",
))


class ReleaseResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.passed_ids = set()

    def addSuccess(self, test):
        super().addSuccess(test)
        self.passed_ids.add(test.id())


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inspect_package(package, root):
    files = {
        "usr/lib/recallweave/recallweave/policy/AGENTS.md": root / "recallweave/policy/AGENTS.md",
        "usr/bin/recallweave": root / "packaging/recallweave",
        "usr/share/applications/recallweave.desktop": root / "packaging/recallweave.desktop",
        "usr/share/doc/recallweave/copyright": root / "LICENSE",
        "usr/share/doc/recallweave/README.md": root / "README.md",
    }
    files.update({f"usr/lib/recallweave/recallweave/{p.name}": p
                  for p in (root / "recallweave").glob("*.py")})
    files.update({f"usr/share/doc/recallweave/docs/{p.name}": p for p in (root / "docs").glob("*.md")})
    ancestors = {str(parent) for name in files for parent in Path(name).parents}
    for flag, expected, directories in (("--fsys-tarfile", files, ancestors),
                                       ("--ctrl-tarfile", {"control": root / "packaging/control"}, {"."})):
        raw = subprocess.check_output(["dpkg-deb", flag, package])
        seen = set()
        with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
            for member in archive:
                name = member.name.removeprefix("./")
                require(member.uid == member.gid == 0, "Package member ownership mismatch")
                if member.isdir():
                    require(name in directories and member.mode == 0o755, "Unexpected package directory")
                    continue
                require(name not in seen and name in expected and member.isfile(), "Unexpected package file")
                require(member.mode == (0o755 if name == "usr/bin/recallweave" else 0o644),
                        "Unexpected package file permissions")
                require(archive.extractfile(member).read() == expected[name].read_bytes(),
                        f"Package file differs from source: {name}")
                seen.add(name)
        require(seen == set(expected), "Missing package files")
    fields = subprocess.check_output(["dpkg-deb", "--show", "--showformat",
                                      "${Package} ${Version} ${Architecture}", package], text=True)
    require(fields.split() == ["recallweave", package.name.split("_")[1], "all"], "Debian metadata mismatch")


SMOKE = """
import json, os, sys
from pathlib import Path
lib = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(lib))
from recallweave import providers, store
from recallweave.isolation import offline_worker
if Path(store.__file__).resolve().parent.parent != lib:
    raise RuntimeError("Unexpected installed module path")
offline_worker()
db = store.Store(Path(sys.argv[2]) / "project.db")
try:
    p = db.project("Synthetic lighthouse")
    mid = db.remember(p, "Inspection day", "Monday", "Agenda", "Monday inspection")
    packet = providers.prepare("Offline", "Auto", "Inspection day?", db.recall(p, "Inspection"))
    answer = providers.run("Offline", packet["route"], packet["context"])
    if packet["memory_ids"] != [mid] or "Monday" not in answer or "Agenda" not in answer:
        raise RuntimeError("Installed offline recall failed")
finally:
    db.close()
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", type=Path, help="fresh directory for package and receipt")
    output = parser.parse_args().output
    require(os.getuid() != 0 and sys.platform == "linux", "Run in an unprivileged Linux job")
    root = Path(__file__).resolve().parents[1]
    os.chdir(root)
    for folder in ("recallweave", "scripts", "tests"):
        for path in (root / folder).glob("*.py"):
            compile(path.read_bytes(), str(path), "exec")
    sys.path.insert(0, str(root))
    loader = unittest.TestLoader()
    suite = loader.discover(str(root / "tests"))
    expected_count = suite.countTestCases()
    result = unittest.TextTestRunner(verbosity=2, resultclass=ReleaseResult).run(suite)
    missing = REQUIRED_TESTS - result.passed_ids
    require(not missing, "Required release tests did not pass: " + ", ".join(sorted(missing)))
    require(not loader.errors and result.wasSuccessful() and not result.skipped
            and result.testsRun == expected_count and expected_count > 0, "Incomplete test suite")

    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        packages = []
        for directory in ("first", "second"):
            target = work / directory
            subprocess.run(["/bin/sh", root / "scripts/build-deb", target], check=True)
            package, = target.glob("recallweave_*_all.deb")
            packages.append(package)
        first, second = packages
        require(first.name == second.name and sha(first) == sha(second), "Builds differ")
        inspect_package(first, root)
        layout = work / "layout"
        subprocess.run(["dpkg-deb", "--extract", first, layout], check=True)
        entry = configparser.ConfigParser(interpolation=None)
        entry.read(layout / "usr/share/applications/recallweave.desktop")
        require(entry["Desktop Entry"]["Exec"] == "recallweave", "Desktop command mismatch")
        subprocess.run(["/bin/sh", "-n", layout / "usr/bin/recallweave"], check=True)
        subprocess.run(["/usr/bin/python3", "-I", "-B", "-c", SMOKE,
                        layout / "usr/lib/recallweave", work], cwd=work, check=True, timeout=15)
        report = {"schema": 1, "package": first.name, "package_sha256": sha(first),
                  "bytes": first.stat().st_size, "tests_passed": result.testsRun, "tests_skipped": 0,
                  "identical_builds": 2, "archive_contents_verified": True, "extracted_offline_recall": True}
        line = json.dumps(report, sort_keys=True)
        if output:
            output.mkdir(parents=True, exist_ok=True)
            require(not any(output.iterdir()), "Output directory must be empty")
            shutil.copyfile(first, output / first.name)
            (output / "ci-receipt.json").write_text(line + "\n", encoding="utf-8")
        print(line)


if __name__ == "__main__":
    main()
