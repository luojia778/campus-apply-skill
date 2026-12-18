# Campus Apply v0.2.2 验收记录

2026-12-19（北京时间） · Windows · 本地候选版 · 基线 `083a9c8`。本轮只使用公开源码、虚构资料、临时数据库与本机合成页面。未访问真实招聘网站和私人项目，未使用真实账号、邮箱或投递浏览器。未向招聘网站发送申请。

## 独立复核包

在仓库外检查 ZIP 成员、路径、类型和长度，逐个解压，核对指纹清单。包内两份 Python 检查导入公开源码和测试辅助模块，使用虚构资料、临时库与模拟页面，注册审计钩子拦截常用联网和进程操作。JS 仅读取公开版 `webforms.py` 中的历史加载表达式，在模拟 DOM 上运行。已审查脚本及被求值表达式，未发现上传、真实写入、读取私人库或修改系统设置的逻辑。审计钩子及 Node VM 均不能替代对被测源码的审查。附件及原始日志未加入仓库。

| 原件 | SHA-256 |
| --- | --- |
| v0.2.1 独立复核包 | `db577d798afe5987dbbb465aa0a1139a7e2f5eb3ca9e37e5510748d0617c3e21` |
| `campus_apply_checks.py` | `ebf5e7530b73d1b2adf7e809d4fd239b560f09e46dbec1281186c74d72c7cacf` |
| `campus_apply_recheck_021.py` | `c8e7437f45514cc940d22e898ae3667415d95b548f3907e16ee670f07074b9d6` |
| `history_gate.js` | `ff072053e5b78fb09383f353f8f7502451653b6347322d4c95307f5cc418fccb` |

逐文件确认 v0.2.1 源码 ZIP 与基线提交一致。原样使用 `python -I -B -X utf8 SCRIPT SOURCE` 和 `node history_gate.js SOURCE` 在隔离目录复跑。首轮 13 项、第二轮 Python 29 项和 JS 4 项为独立检查，不并入项目测试总数。

| 原始脚本 | v0.2.1 通过 | v0.2.1 失败 | v0.2.2 通过 | v0.2.2 失败 |
| --- | ---: | ---: | ---: | ---: |
| 首轮 Python | 13 | 0 | 13 | 0 |
| 第二轮 Python | 14 | 15 | 29 | 0 |
| JS 加载判断 | 3 | 1 | 4 | 0 |

## 逐项复核

16 个未达预期的场景均在原基线上复现。没有判为误报的场景，也没有证据表明这些模拟输入曾导致实际误投。旧版通过的对照均继续通过。

| 组别与检查 | 原行为 | 修复后与项目验证 |
| --- | --- | --- |
| A `filtered_refresh_grant` | 本科筛选先丢掉已关闭的硕士岗，旧授权有效 | 已知岗位的变动独立核对，保留冲突和旧事实。合成终审中发现关闭，授权清零、未建申请行、提交请求为零。相似但无关的岗位不撤销该授权 |
| A `same_url_degree_conflict` | 同链接摘要改为硕士，仍按本科放行 | 新学历、专业或届别与原条件冲突时转待核，重新核对后再授权 |
| B `unrelated_id_placement` | 备注中的原志愿号被识别为当前编号 | 只读当前职位专属字段或支持的固定列，错误记录保持待核验 |
| B `other_code_receipt_equal_target` | 回执号碰巧等于目标编号也能确认 | 分开核对职位和回执，不允许相互替代 |
| B `placeholder_receipt` | 文字 null 被认为有效 | 门户、通用表单及台账校验占位值。合成申请共一次，错号、冲突、占位均不入账，正确回执只确认一次 |
| B `blocked_with_nav_history` | 无关导航标记覆盖历史区未加载状态 | 未加载优先，导航区不作完成证据。JS 表达式及合成浏览器均验证，真正加载完成可正常继续 |
| C `counsellor_contact_in_resume` | 辅导员联系方式被归到本人 | 识别师长及第三方区块，仅在明确切回本人时恢复本人联系方式 |
| C `third_party_subheading` | “基本信息”将第三方归属重置 | 通用小标题继承所属区块，保留明确本人信息对照 |
| C `counsellor_contact_on_form` | 辅导员栏借用了本人手机号 | 合成表单中本人字段正常，第三方字段缺值待核，零提交 |
| D `named_associate_mapping_after_hiding` | 隐藏专科后，本科学校被填入专科栏 | 按指定层级唯一匹配，多段同级或被隐藏时待核。完整展示时验证实际模拟请求中两校未错位 |
| D `complete_education_wording` | 五种完整教育经历提示漏识别 | 覆盖从高中起、全部填写及词序变化，并保留只需最高学历等反例 |
| E `labelled_full_width_gpa` | 全角 GPA 进入自我介绍 | 统一全半角、大小写及空白后检查展示副本、定向语句和最终映射值，原始资料保持不变 |
| F `major_preferred` | 其他专业亦可仍被排除 | 区分优先项、明确排除和待核线索，冲突需回官网核实 |
| F `cross_page_weak_cache` | 翻页后同名卡片复用上页否定结果 | 无链接卡片按页和站内筛选条件隔离缓存，验证预算耗尽后续查及两条不同详情均入库 |
| F `false_exhaustion` | 相同列表导致第三页未读取 | 使用明确结束标志和有限预算，保留页内断点和缓存时效对照 |
| G `codes_distinct` | 编号 1-23 与 12-3 静默合并 | 保留分隔符及大小写，编号不明确时复核。旧库重建索引，疑似碰撞保留历史并标记，禁止推测拆分 |

## 全量项目测试

从暂存区向两个全新目录各导出 53 个文件，分别使用 Windows Python 3.11.9 新建虚拟环境，通过本地 wheel 安装依赖。`pip check` 和官方 `quick_validate.py` 通过。采用 Playwright 1.66.1、cryptography 51.0.1、pypdf 7.4.1、PyYAML 6.0.5。项目级和用户级安装均通过临时 Codex `skills/list` 发现验证。未创建模型对话。测试方法见[贡献指南](../CONTRIBUTING.md)。

原有 129 个测试方法名称和函数语法树均保留。新增 21 个方法。在合成页面辅助函数中增加可切换的错误回执场景。两套浏览器跑的是相同用例，不能合并计算独立用例数。

Chrome 与 Edge 各通过 150/150 项，失败、错误、跳过均为 0。用时分别为 153.276 秒和 155.487 秒。

| 测试模块 | 原有 | 新增 | Chrome 通过 | Edge 通过 |
| --- | ---: | ---: | ---: | ---: |
| `test_coordination` | 16 | 1 | 17 | 17 |
| `test_discovery` | 18 | 2 | 20 | 20 |
| `test_jobs` | 13 | 2 | 15 | 15 |
| `test_portals` | 19 | 5 | 24 | 24 |
| `test_release` | 6 | 0 | 6 | 6 |
| `test_resume` | 16 | 2 | 18 | 18 |
| `test_vault` | 9 | 0 | 9 | 9 |
| `test_webforms` | 13 | 4 | 17 | 17 |
| `test_workflow` | 19 | 5 | 24 | 24 |

<details>
<summary>展开完整逐项结果</summary>

**test_coordination.py**

| 用例 | 来源 | Chrome | Edge |
| --- | --- | --- | --- |
| `Local.test_changed_revision_cannot_rebind_editor` | 原有 | 通过 | 通过 |
| `Local.test_conflict_while_setting_passphrase_cannot_overwrite_external_draft` | 原有 | 通过 | 通过 |
| `Local.test_desktop_import_navigate_review_and_commit` | 原有 | 通过 | 通过 |
| `Local.test_display_partial_update_and_reimport` | 原有 | 通过 | 通过 |
| `Local.test_editor_migrates_draft_and_keeps_unsaved_changes` | 原有 | 通过 | 通过 |
| `Local.test_official_cli_local_file_and_list_only` | 原有 | 通过 | 通过 |
| `Local.test_plain_file_requires_acknowledgment_and_intro_adapts_to_actual_control` | 原有 | 通过 | 通过 |
| `Local.test_preferred_major_and_conflicting_summary_retained_for_review` | 新增 | 通过 | 通过 |
| `Local.test_profile_revision_stale_draft_preferences_and_privacy` | 原有 | 通过 | 通过 |
| `Local.test_provider_resume_after_network_interruption` | 原有 | 通过 | 通过 |
| `Local.test_public_index_local_screening_and_aliases` | 原有 | 通过 | 通过 |
| `Local.test_public_visit_no_cross_host_signatures_or_writes` | 原有 | 通过 | 通过 |
| `Local.test_review_requires_current_evidence_and_exact_corporate_identity` | 原有 | 通过 | 通过 |
| `Local.test_source_backoff_independent_resume_and_lock` | 原有 | 通过 | 通过 |
| `Local.test_third_party_import_requires_own_contacts_in_preview` | 原有 | 通过 | 通过 |
| `Local.test_unfinished_claim_revoked_on_worker_recovery` | 原有 | 通过 | 通过 |
| `Local.test_watch_incremental_reopen_stop_and_manual_retry` | 原有 | 通过 | 通过 |

**test_discovery.py**

| 用例 | 来源 | Chrome | Edge |
| --- | --- | --- | --- |
| `Discovery.test_07_legacy_missing_label_and_expiry` | 原有 | 通过 | 通过 |
| `Discovery.test_07_update_marker_changes_and_reset_refresh` | 原有 | 通过 | 通过 |
| `Discovery.test_08_detail_priority_incomplete_evidence_and_remote_filter` | 原有 | 通过 | 通过 |
| `Discovery.test_08_local_files_with_missing_jd_do_not_claim_mismatch` | 原有 | 通过 | 通过 |
| `Discovery.test_08_only_detail_contains_keyword_and_major` | 原有 | 通过 | 通过 |
| `Discovery.test_08_progress_survives_restart_reordering_and_changed_card` | 原有 | 通过 | 通过 |
| `Discovery.test_browser_local_keyword_in_detail_only` | 原有 | 通过 | 通过 |
| `Discovery.test_committed_page_survives_interruption_and_filters_stay_local` | 原有 | 通过 | 通过 |
| `Discovery.test_explicit_exclusions_ranges_and_ambiguous_compounds` | 原有 | 通过 | 通过 |
| `Discovery.test_full_browser_select_scroll_detail_return` | 原有 | 通过 | 通过 |
| `Discovery.test_no_cross_site_or_mutations` | 原有 | 通过 | 通过 |
| `Discovery.test_no_jinli_network_or_sensitive_terms` | 原有 | 通过 | 通过 |
| `Discovery.test_partial_details_and_unavailable_fields_are_not_negative_evidence` | 原有 | 通过 | 通过 |
| `Discovery.test_provider_repeating_without_end_marker_respects_page_budget` | 新增 | 通过 | 通过 |
| `Discovery.test_same_page_budget_and_following_page_interruption` | 原有 | 通过 | 通过 |
| `Discovery.test_saved_pages_resume_incremental_and_filter` | 原有 | 通过 | 通过 |
| `Discovery.test_saved_text_deduplicated_across_platforms` | 原有 | 通过 | 通过 |
| `Discovery.test_shared_list_url_is_not_a_job_id` | 原有 | 通过 | 通过 |
| `Discovery.test_user_pasted_visible_cards` | 原有 | 通过 | 通过 |
| `Discovery.test_weak_cards_are_page_scoped_and_identical_lists_do_not_end_search` | 新增 | 通过 | 通过 |

**test_jobs.py**

| 用例 | 来源 | Chrome | Edge |
| --- | --- | --- | --- |
| `Listings.test_aggregators_never_pass_as_issuer` | 原有 | 通过 | 通过 |
| `Listings.test_ambiguous_or_contradictory_conditions_and_untrusted_feed` | 原有 | 通过 | 通过 |
| `Listings.test_bad_rows_and_links_do_not_block_valid_entries` | 原有 | 通过 | 通过 |
| `Listings.test_bind_list_without_city_or_with_city_options` | 原有 | 通过 | 通过 |
| `Listings.test_binding_does_not_override_conflicts` | 原有 | 通过 | 通过 |
| `Listings.test_hard_preferred_optional_and_unknown` | 原有 | 通过 | 通过 |
| `Listings.test_identifiers_keep_separators_and_case_even_with_identical_titles` | 新增 | 通过 | 通过 |
| `Listings.test_incremental_scan_filters_and_restart` | 原有 | 通过 | 通过 |
| `Listings.test_page_failure_does_not_lose_previous_progress` | 原有 | 通过 | 通过 |
| `Listings.test_platform_links_only_and_official_resolution` | 原有 | 通过 | 通过 |
| `Listings.test_public_jobposting_schema_is_a_lead_only` | 原有 | 通过 | 通过 |
| `Listings.test_repeated_pages_and_refresh_of_resolved_leads` | 原有 | 通过 | 通过 |
| `Listings.test_same_job_cross_platform_and_different_official_codes` | 原有 | 通过 | 通过 |
| `Listings.test_same_link_changed_threshold_cannot_reuse_old_requirements` | 新增 | 通过 | 通过 |
| `Listings.test_url_tracking_and_updated_jd` | 原有 | 通过 | 通过 |

**test_portals.py**

| 用例 | 来源 | Chrome | Edge |
| --- | --- | --- | --- |
| `Authority.test_api_rejects_duplicate_nested_and_hidden_values` | 原有 | 通过 | 通过 |
| `Authority.test_external_script_is_anonymous_pinned_and_blocked_after_entry` | 原有 | 通过 | 通过 |
| `Authority.test_gui_confirmation_must_be_true` | 原有 | 通过 | 通过 |
| `Authority.test_manual_login_limited_routes` | 原有 | 通过 | 通过 |
| `Authority.test_same_origin_other_moka_tenant` | 原有 | 通过 | 通过 |
| `Authority.test_third_party_and_unknown_pages` | 原有 | 通过 | 通过 |
| `SyntheticPortals.test_02_owner_blocks_beside_applicant` | 原有 | 通过 | 通过 |
| `SyntheticPortals.test_03_async_empty_then_same_role_no_post` | 原有 | 通过 | 通过 |
| `SyntheticPortals.test_03_final_check_rejects_loading_partial_and_contradiction` | 原有 | 通过 | 通过 |
| `SyntheticPortals.test_03_loaded_empty_dynamic_history_and_remaining_quota` | 原有 | 通过 | 通过 |
| `SyntheticPortals.test_04_distinct_choices_full_and_exact_overlap_can_apply` | 原有 | 通过 | 通过 |
| `SyntheticPortals.test_beisen_phoenix_multipart_and_receipt` | 原有 | 通过 | 通过 |
| `SyntheticPortals.test_encrypted_offline_journey_with_reopen_and_reconciliation` | 原有 | 通过 | 通过 |
| `SyntheticPortals.test_feishu_semi_json_and_uncertain_result` | 原有 | 通过 | 通过 |
| `SyntheticPortals.test_filtered_closure_during_final_review_invalidates_grant` | 新增 | 通过 | 通过 |
| `SyntheticPortals.test_full_education_notice_requires_review_if_filtered` | 原有 | 通过 | 通过 |
| `SyntheticPortals.test_history_marker_must_belong_to_history_not_navigation` | 新增 | 通过 | 通过 |
| `SyntheticPortals.test_identity_challenge_contract_and_cancellation` | 原有 | 通过 | 通过 |
| `SyntheticPortals.test_misplaced_code_and_placeholder_stay_pending_then_verify_once` | 新增 | 通过 | 通过 |
| `SyntheticPortals.test_moka_repeated_fields_and_independent_center` | 原有 | 通过 | 通过 |
| `SyntheticPortals.test_nested_counsellor_group_does_not_borrow_applicant_data` | 新增 | 通过 | 通过 |
| `SyntheticPortals.test_recheck_identity_and_grant_after_final_confirmation` | 原有 | 通过 | 通过 |
| `SyntheticPortals.test_school_level_binding_and_full_history_notice` | 新增 | 通过 | 通过 |
| `SyntheticPortals.test_select_codes_match_labels_and_block_code_drift` | 原有 | 通过 | 通过 |

**test_release.py**

| 用例 | 来源 | Chrome | Edge |
| --- | --- | --- | --- |
| `Release.test_allowlist` | 原有 | 通过 | 通过 |
| `Release.test_demo_offline_interaction_and_small_screens` | 原有 | 通过 | 通过 |
| `Release.test_isolated_installer_exact_copy_no_unreviewed_files_or_overwrite` | 原有 | 通过 | 通过 |
| `Release.test_metadata` | 原有 | 通过 | 通过 |
| `Release.test_rules` | 原有 | 通过 | 通过 |
| `Release.test_standalone_without_site_packages` | 原有 | 通过 | 通过 |

**test_resume.py**

| 用例 | 来源 | Chrome | Edge |
| --- | --- | --- | --- |
| `TestResume.test_associate_fallback_and_display_validation` | 原有 | 通过 | 通过 |
| `TestResume.test_bad_fields` | 原有 | 通过 | 通过 |
| `TestResume.test_blank_or_unrecognized` | 原有 | 通过 | 通过 |
| `TestResume.test_both_contact_orders_and_owner_reset` | 原有 | 通过 | 通过 |
| `TestResume.test_corrupt_or_unsupported` | 原有 | 通过 | 通过 |
| `TestResume.test_display_does_not_change_stored_facts` | 原有 | 通过 | 通过 |
| `TestResume.test_docx` | 原有 | 通过 | 通过 |
| `TestResume.test_extract_only` | 原有 | 通过 | 通过 |
| `TestResume.test_form_owner_labels` | 原有 | 通过 | 通过 |
| `TestResume.test_ignore_family_and_reference_contacts` | 原有 | 通过 | 通过 |
| `TestResume.test_nested_generic_headings_do_not_release_third_party_contact` | 新增 | 通过 | 通过 |
| `TestResume.test_no_partial_claims` | 原有 | 通过 | 通过 |
| `TestResume.test_normalized_gpa_labels_filtered_without_changing_fact_store` | 新增 | 通过 | 通过 |
| `TestResume.test_pdf` | 原有 | 通过 | 通过 |
| `TestResume.test_split_labels_and_unknown_sections` | 原有 | 通过 | 通过 |
| `TestResume.test_text` | 原有 | 通过 | 通过 |
| `TestResume.test_third_party_fields_same_line_and_multiline` | 原有 | 通过 | 通过 |
| `TestResume.test_unknowns_and_conflicts` | 原有 | 通过 | 通过 |

**test_vault.py**

| 用例 | 来源 | Chrome | Edge |
| --- | --- | --- | --- |
| `VaultTests.test_cancel_and_mismatch` | 原有 | 通过 | 通过 |
| `VaultTests.test_current_user_dpapi` | 原有 | 通过 | 通过 |
| `VaultTests.test_ledger_and_files` | 原有 | 通过 | 通过 |
| `VaultTests.test_migrate_and_reopen` | 原有 | 通过 | 通过 |
| `VaultTests.test_missing_library_and_terminal` | 原有 | 通过 | 通过 |
| `VaultTests.test_plain_and_explicit_consent` | 原有 | 通过 | 通过 |
| `VaultTests.test_rollback` | 原有 | 通过 | 通过 |
| `VaultTests.test_stale_client_and_missing_metadata` | 原有 | 通过 | 通过 |
| `VaultTests.test_wrong_passphrase_and_tamper` | 原有 | 通过 | 通过 |

**test_webforms.py**

| 用例 | 来源 | Chrome | Edge |
| --- | --- | --- | --- |
| `FormsTest.test_attachments` | 原有 | 通过 | 通过 |
| `FormsTest.test_gate_before_browser` | 原有 | 通过 | 通过 |
| `FormsTest.test_generic_history_union_requires_complete_detail` | 原有 | 通过 | 通过 |
| `FormsTest.test_generic_receipt_placeholders_and_wrong_code` | 新增 | 通过 | 通过 |
| `FormsTest.test_guard_rejection` | 原有 | 通过 | 通过 |
| `FormsTest.test_hidden_fields_and_unknown_ownership_never_fall_back` | 原有 | 通过 | 通过 |
| `FormsTest.test_history_wording_and_negative_controls` | 新增 | 通过 | 通过 |
| `FormsTest.test_hosts` | 原有 | 通过 | 通过 |
| `FormsTest.test_login_endpoint` | 原有 | 通过 | 通过 |
| `FormsTest.test_mapping_rejects_credentials_and_unbound_controls` | 原有 | 通过 | 通过 |
| `FormsTest.test_named_education_and_final_display_filter` | 新增 | 通过 | 通过 |
| `FormsTest.test_policy` | 原有 | 通过 | 通过 |
| `FormsTest.test_raw_identifiers_cannot_collapse_case_or_separator` | 新增 | 通过 | 通过 |
| `FormsTest.test_sample` | 原有 | 通过 | 通过 |
| `FormsTest.test_synthetic_site` | 原有 | 通过 | 通过 |
| `FormsTest.test_unavailable_fields` | 原有 | 通过 | 通过 |
| `FormsTest.test_unexpected_payload` | 原有 | 通过 | 通过 |

**test_workflow.py**

| 用例 | 来源 | Chrome | Edge |
| --- | --- | --- | --- |
| `Cli.test_cli_defaults_redact_profile_and_require_online_flag` | 原有 | 通过 | 通过 |
| `Cli.test_demo_does_not_touch_selected_profile` | 原有 | 通过 | 通过 |
| `Journal.test_04_scoped_union_live_plan_and_changed_account` | 原有 | 通过 | 通过 |
| `Journal.test_05_external_company_late_binding_legacy_reopen` | 原有 | 通过 | 通过 |
| `Journal.test_06_alt_source_conflict_revoke_preserve_and_review` | 原有 | 通过 | 通过 |
| `Journal.test_10_live_timeout_never_retried` | 原有 | 通过 | 通过 |
| `Journal.test_10_retry_budget_survives_restart_explicit_preview_releases_hold` | 原有 | 通过 | 通过 |
| `Journal.test_10_watch_transient_recovers_only_failed_preview` | 原有 | 通过 | 通过 |
| `Journal.test_crash_after_guard_then_verify_without_second_click` | 原有 | 通过 | 通过 |
| `Journal.test_expiry_and_claim` | 原有 | 通过 | 通过 |
| `Journal.test_explicit_employer_closure_blocks_existing_authority` | 新增 | 通过 | 通过 |
| `Journal.test_filtered_update_requires_exact_identity_to_revoke` | 新增 | 通过 | 通过 |
| `Journal.test_idle_backoff_ignores_heartbeat` | 原有 | 通过 | 通过 |
| `Journal.test_index_and_saved_filters_do_not_hide_stale_evidence` | 新增 | 通过 | 通过 |
| `Journal.test_job_updates_invalidate_permission` | 原有 | 通过 | 通过 |
| `Journal.test_kernel_lock_crash_recovery_and_sql_rollback` | 原有 | 通过 | 通过 |
| `Journal.test_no_authorization_no_browser` | 原有 | 通过 | 通过 |
| `Journal.test_preflight_revocation_uses_fresh_connection` | 原有 | 通过 | 通过 |
| `Journal.test_private_paths` | 原有 | 通过 | 通过 |
| `Journal.test_profile_change_and_limit` | 原有 | 通过 | 通过 |
| `Journal.test_protect_cross_platform_and_reopen` | 原有 | 通过 | 通过 |
| `Journal.test_queue_isolation_and_progress` | 原有 | 通过 | 通过 |
| `Journal.test_remote_requirement_change_is_evidence_only` | 新增 | 通过 | 通过 |
| `Journal.test_upgrade_separated_code_keys_and_history_preservation` | 新增 | 通过 | 通过 |

</details>

## 安装、迁移与隐私

- 独立安装、重复安装不覆盖、标准库禁网演示、向导编辑和无授权禁止提交纳入项目测试。测试使用实际 Tk 控件，合成网站请求在内存中处理。浏览器未接入真实会话。本轮模拟测试中产生的请求均为虚构数据。
- v0.2.1 原始源码分别建立明文、口令加密和 Windows DPAPI 三种虚构数据库，包含草稿、预演、回执、外部申请、授权和一条已发生编号碰撞的历史。升级到 v0.2.2 并再次打开，确认授权清零、旧回执可读、已登记记录防重、疑似碰撞标记有效。比对资料、草稿、预演、申请表原始行和加密版本值均一致。SQLite 完整性和外键检查通过。
- 仅纳入清单中的 53 个源码文件，独立安装目录包含其中 28 个。敏感扫描涵盖个人标识、非示例邮箱、凭据、加密材料、设备路径、会话和非文本数据。发布前逐项核查已修改文件及 Git 署名。原复核包、外部脚本、原始日志、数据库及浏览器配置均不进入分发包。
- [安装与操作指南](../README.md) · [资料保护范围](../.agents/skills/campus-apply/references/privacy.md) · [持续运行和升级](../.agents/skills/campus-apply/references/operations.md)

## 剩余风险

- 旧版曾丢弃的原始编号无法仅凭合并结果恢复。疑似碰撞需人工核实，同一人同一企业相似岗位的防重仍然有效。旧版前台进程需先停止，备份数据后再用新版打开，勿并行写入同一数据库。
- 新证据必须能明确关联到旧岗位才可撤销其授权。站点别名、动态重排、缺失标识和缓存时效仍可能影响覆盖率。可使用 `--reset` 强制复查。专业偏好不能证明资格。
- 隐私过滤依赖可识别的字段和标签。无标签分数、复杂排版及原始 PDF、Word 附件需本人另行核对。开关不会改写原件。
- 本轮未验证真实站点、真实账号和真实申请，也未做 macOS 或 Linux 原生验收。未知组件、授权挑战和不完整历史转人工，结果不明不重发。

## 仅作历史参考的 v0.2.0 只读观察（2026-12-18 UTC）

本节只说明当次可读取的公开内容。全程未调用现有投递浏览器、未登录企业账号、未处理邮箱、未上传附件或发起真实申请。

- **锦鲤求职**　使用公开搜索索引中的两条摘要检查专业和届别。一次内存测试保留一条近似方向、另一条因依据不足未纳入，重放没有新增。按[站点服务协议](https://jinliqiuzhi.com/terms/)不使用本站脚本抓取。没有测试该站登录态、直连授权 API 或自动翻页。
- **[Offer派岗位雷达](https://www.offerpai.com.cn/jobs)**　全新 Chrome 访客上下文，站内校招、软件关键词、上海、本科及软件工程专业。首轮 24 张卡片合并为 23 条，重开浏览器后从第二页新增 24 条，两轮分别打开一条详情。合计 47 条线索均待核对。网页自身对公开列表和计数使用查询型 POST。没有操作申请入口。早期一次续查出现冷启动超时，延长等待后完成两轮。
- **[北森](https://beisen.zhiye.com/campus/jobs)、[Moka](https://app.mokahr.com/campus-recruitment/quectel/65934)、[飞书招聘](https://bytedance.jobs.feishu.cn/campus/position)**　匿名浏览器限 GET 和 HEAD，观察到公开入口与招聘相关文字。另用产品只读模块在一条飞书公开单岗详情读到职责、任职要求、学历和专业。严格的浏览器写入策略单独拦截了一个 Moka 入口的重定向。仅放行静态资源不会使全部动态页面可用。

## 未验证和需人工处理

- 没有在真实账号上测试登录后资料识别、上传、保存、正式投递或回执回读。没有实投成功率或全平台兼容结论。合成组件验证不能代替租户协议和授权。
- 尚未做 macOS、Linux 原生安装验收或真实 Edge 会话验收。跨平台口令模式已在 Windows 中测试。扫描件需本地 OCR，旧 DOC 需先转 DOCX。
- 真实站点的跨域登录、未识别多页动态写入、验证挑战、个人声明及协议需人工处理。前台工作结束后不会自动重启。
- 敏感扫描按审核清单和规则运行，不能证明数据已完全匿名。人工复核仍需检查样例、链接、注释、提交署名与实际归档内容。
