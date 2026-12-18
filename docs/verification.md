# Campus Apply v0.2.1 验收记录

2026-12-19（北京时间） · Windows · 本地候选版 · 基线 `46ddaeb`。本轮只用虚构资料、临时目录和本机合成站点。**未做真实招聘站只读访问、登录、保存、上传或投递。** v0.2.0 的历史观察列在文末，仅供了解验证范围。

## 外部检查与判断

原检查包 SHA-256 为 `8b36983591394175655bde77931a48fd8d7a36757569f6d0d27cb49291622e2e`。逐项检查路径、大小与类型，包内仅一个 `campus_apply_checks.py`，脚本 SHA-256 为 `ebf5e7530b73d1b2adf7e809d4fd239b560f09e46dbec1281186c74d72c7cacf`。脚本执行被测公开代码与两个测试模块，使用内存库、临时文件、虚构资料和模拟页面，安装审计钩子拦截常用联网与启动进程调用。未发现下载、读取私人库或向外传输的逻辑。审计钩子本身不能替代可信的被测源码和隔离目录。

同一原件在仓库外运行，使用 `python -I -B -X utf8 campus_apply_checks.py SOURCE`。v0.2.0 从原公开源码包解压，v0.2.1 从审核过的暂存区导出。基线 3 项对照通过、10 项断言失败，修复后 13 项通过。明确的本人联系方式、已有同岗和外部投递保护三项对照均持续通过。独立复现支持全部十项结论，不能由此推断曾发生真实误投。

原检查对 02、04 等场景允许抛出异常即通过。例如 04 在预演后才新增本地记录，新版会先拒绝过期预演。项目回归额外重建有效预演，再分别验证跨渠道合计、完全重合、额度剩余和模拟请求次数。仅凭原脚本无法验证真实 DOM、真实账号状态或加密窗口的完整交互。脚本及原始日志不进入发布包。

| 编号及检查 | 修复前 | 修复后与项目证据 |
| --- | --- | --- |
| 01 `parse_other_person` | 同行第三方电话和邮箱归到本人 | `resume` 分段识别信息归属，覆盖两种顺序、跨行、亲属和推荐人。本人缺项继续显示 |
| 02 `form_other_person` | 紧急联系人借用本人资料 | `portals` 与 `webforms` 检查区块、字段和标签，合成表单中本人字段正常、他人字段待核 |
| 03 `loading_is_not_empty` | 加载中的零条被当成空历史 | 两次检查要求稳定、完整且有完成依据。延迟同岗、慢加载、分页和矛盾状态零提交，真正空态可继续 |
| 04 `choice_union` | 两处分别计数漏掉另一岗 | `workflow` 绑定预演与本地记录，通用和门户适配器合并明细。上限二时不同两岗阻断，相同一岗可继续 |
| 05 `protected_company_resolved` | 后补企业未占额度 | 按可靠的当前岗位关联计数，保留旧库申请原行。冲突转人工，重开库后验证 |
| 06 `changed_job_facts` | 换链接后仍按旧条件可投 | 保存来源差异并转待核，失效旧授权。重新核对官网后才能解除冲突，已有证据保留 |
| 07 `offer_cache_update` | 更新标签丢失，继续使用旧 JD | 保存标签，卡片变更重查。稳定日期 6 小时、缺可靠标记 15 分钟，测试含过期、时钟回拨与重置 |
| 08 `keyword_only_in_description` | 列表未命中就排除 | 先补查 JD，证据不足保留待核。详情预算耗尽支持页内续查，覆盖中断和重排 |
| 09 `enable_encryption_keep_draft` | 启用加密后当前窗口不能保存 | 核验原草稿和资料版本再更新编辑标识，保留未保存修改。外部并发修改继续阻断 |
| 10 `transient_preview` | 同日无新输入时不恢复 | 离线瞬时异常等待一轮、两轮再分别重试，最多三次尝试，重启不清零。真实写入不重试 |

## 全量离线验证

两个独立空目录分别导出 53 个文件，不含 Git 元数据。各自新建 Python 3.11.9 虚拟环境，使用本地 wheel 离线安装。`pip check`、官方 `quick_validate.py`、临时项目级与用户级 Codex `skills/list` 均通过。未创建模型对话。Playwright 1.66.1、cryptography 51.0.1、pypdf 7.4.1、PyYAML 6.0.5。测试命令见[贡献指南](../CONTRIBUTING.md)。

旧版 96 项全部保留，95 项测试函数的语法树相同，另 1 项桌面向导测试仅追加展示设置操作和断言。共新增 33 项。两套浏览器运行相同用例，数量不能相加。表单页面和响应均由本地合成，使用新建浏览器上下文。

Chrome 与 Edge 各通过 129/129 项，失败、错误、跳过均为 0。用时分别为 129.831 秒和 128.750 秒。

| 测试模块 | 原有 | 新增 | Chrome 通过 | Edge 通过 |
| --- | ---: | ---: | ---: | ---: |
| `test_coordination` | 11 | 5 | 16 | 16 |
| `test_discovery` | 9 | 9 | 18 | 18 |
| `test_jobs` | 13 | 0 | 13 | 13 |
| `test_portals` | 13 | 6 | 19 | 19 |
| `test_release` | 6 | 0 | 6 | 6 |
| `test_resume` | 11 | 5 | 16 | 16 |
| `test_vault` | 9 | 0 | 9 | 9 |
| `test_webforms` | 11 | 2 | 13 | 13 |
| `test_workflow` | 13 | 6 | 19 | 19 |

<details>
<summary>展开完整逐项结果</summary>

**test_coordination.py**

| 用例 | 来源 | Chrome | Edge |
| --- | --- | --- | --- |
| `Local.test_changed_revision_cannot_rebind_editor` | 新增 | 通过 | 通过 |
| `Local.test_conflict_while_setting_passphrase_cannot_overwrite_external_draft` | 新增 | 通过 | 通过 |
| `Local.test_desktop_import_navigate_review_and_commit` | 原有并追加断言 | 通过 | 通过 |
| `Local.test_display_partial_update_and_reimport` | 新增 | 通过 | 通过 |
| `Local.test_editor_migrates_draft_and_keeps_unsaved_changes` | 新增 | 通过 | 通过 |
| `Local.test_official_cli_local_file_and_list_only` | 原有 | 通过 | 通过 |
| `Local.test_plain_file_requires_acknowledgment_and_intro_adapts_to_actual_control` | 原有 | 通过 | 通过 |
| `Local.test_profile_revision_stale_draft_preferences_and_privacy` | 原有 | 通过 | 通过 |
| `Local.test_provider_resume_after_network_interruption` | 原有 | 通过 | 通过 |
| `Local.test_public_index_local_screening_and_aliases` | 原有 | 通过 | 通过 |
| `Local.test_public_visit_no_cross_host_signatures_or_writes` | 原有 | 通过 | 通过 |
| `Local.test_review_requires_current_evidence_and_exact_corporate_identity` | 原有 | 通过 | 通过 |
| `Local.test_source_backoff_independent_resume_and_lock` | 原有 | 通过 | 通过 |
| `Local.test_third_party_import_requires_own_contacts_in_preview` | 新增 | 通过 | 通过 |
| `Local.test_unfinished_claim_revoked_on_worker_recovery` | 原有 | 通过 | 通过 |
| `Local.test_watch_incremental_reopen_stop_and_manual_retry` | 原有 | 通过 | 通过 |

**test_discovery.py**

| 用例 | 来源 | Chrome | Edge |
| --- | --- | --- | --- |
| `Discovery.test_07_legacy_missing_label_and_expiry` | 新增 | 通过 | 通过 |
| `Discovery.test_07_update_marker_changes_and_reset_refresh` | 新增 | 通过 | 通过 |
| `Discovery.test_08_detail_priority_incomplete_evidence_and_remote_filter` | 新增 | 通过 | 通过 |
| `Discovery.test_08_local_files_with_missing_jd_do_not_claim_mismatch` | 新增 | 通过 | 通过 |
| `Discovery.test_08_only_detail_contains_keyword_and_major` | 新增 | 通过 | 通过 |
| `Discovery.test_08_progress_survives_restart_reordering_and_changed_card` | 新增 | 通过 | 通过 |
| `Discovery.test_browser_local_keyword_in_detail_only` | 新增 | 通过 | 通过 |
| `Discovery.test_committed_page_survives_interruption_and_filters_stay_local` | 原有 | 通过 | 通过 |
| `Discovery.test_explicit_exclusions_ranges_and_ambiguous_compounds` | 原有 | 通过 | 通过 |
| `Discovery.test_full_browser_select_scroll_detail_return` | 原有 | 通过 | 通过 |
| `Discovery.test_no_cross_site_or_mutations` | 原有 | 通过 | 通过 |
| `Discovery.test_no_jinli_network_or_sensitive_terms` | 原有 | 通过 | 通过 |
| `Discovery.test_partial_details_and_unavailable_fields_are_not_negative_evidence` | 新增 | 通过 | 通过 |
| `Discovery.test_same_page_budget_and_following_page_interruption` | 新增 | 通过 | 通过 |
| `Discovery.test_saved_pages_resume_incremental_and_filter` | 原有 | 通过 | 通过 |
| `Discovery.test_saved_text_deduplicated_across_platforms` | 原有 | 通过 | 通过 |
| `Discovery.test_shared_list_url_is_not_a_job_id` | 原有 | 通过 | 通过 |
| `Discovery.test_user_pasted_visible_cards` | 原有 | 通过 | 通过 |

**test_jobs.py**

| 用例 | 来源 | Chrome | Edge |
| --- | --- | --- | --- |
| `Listings.test_aggregators_never_pass_as_issuer` | 原有 | 通过 | 通过 |
| `Listings.test_ambiguous_or_contradictory_conditions_and_untrusted_feed` | 原有 | 通过 | 通过 |
| `Listings.test_bad_rows_and_links_do_not_block_valid_entries` | 原有 | 通过 | 通过 |
| `Listings.test_bind_list_without_city_or_with_city_options` | 原有 | 通过 | 通过 |
| `Listings.test_binding_does_not_override_conflicts` | 原有 | 通过 | 通过 |
| `Listings.test_hard_preferred_optional_and_unknown` | 原有 | 通过 | 通过 |
| `Listings.test_incremental_scan_filters_and_restart` | 原有 | 通过 | 通过 |
| `Listings.test_page_failure_does_not_lose_previous_progress` | 原有 | 通过 | 通过 |
| `Listings.test_platform_links_only_and_official_resolution` | 原有 | 通过 | 通过 |
| `Listings.test_public_jobposting_schema_is_a_lead_only` | 原有 | 通过 | 通过 |
| `Listings.test_repeated_pages_and_refresh_of_resolved_leads` | 原有 | 通过 | 通过 |
| `Listings.test_same_job_cross_platform_and_different_official_codes` | 原有 | 通过 | 通过 |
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
| `SyntheticPortals.test_02_owner_blocks_beside_applicant` | 新增 | 通过 | 通过 |
| `SyntheticPortals.test_03_async_empty_then_same_role_no_post` | 新增 | 通过 | 通过 |
| `SyntheticPortals.test_03_final_check_rejects_loading_partial_and_contradiction` | 新增 | 通过 | 通过 |
| `SyntheticPortals.test_03_loaded_empty_dynamic_history_and_remaining_quota` | 新增 | 通过 | 通过 |
| `SyntheticPortals.test_04_distinct_choices_full_and_exact_overlap_can_apply` | 新增 | 通过 | 通过 |
| `SyntheticPortals.test_beisen_phoenix_multipart_and_receipt` | 原有 | 通过 | 通过 |
| `SyntheticPortals.test_encrypted_offline_journey_with_reopen_and_reconciliation` | 原有 | 通过 | 通过 |
| `SyntheticPortals.test_feishu_semi_json_and_uncertain_result` | 原有 | 通过 | 通过 |
| `SyntheticPortals.test_full_education_notice_requires_review_if_filtered` | 新增 | 通过 | 通过 |
| `SyntheticPortals.test_identity_challenge_contract_and_cancellation` | 原有 | 通过 | 通过 |
| `SyntheticPortals.test_moka_repeated_fields_and_independent_center` | 原有 | 通过 | 通过 |
| `SyntheticPortals.test_recheck_identity_and_grant_after_final_confirmation` | 原有 | 通过 | 通过 |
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
| `TestResume.test_associate_fallback_and_display_validation` | 新增 | 通过 | 通过 |
| `TestResume.test_bad_fields` | 原有 | 通过 | 通过 |
| `TestResume.test_blank_or_unrecognized` | 原有 | 通过 | 通过 |
| `TestResume.test_both_contact_orders_and_owner_reset` | 新增 | 通过 | 通过 |
| `TestResume.test_corrupt_or_unsupported` | 原有 | 通过 | 通过 |
| `TestResume.test_display_does_not_change_stored_facts` | 新增 | 通过 | 通过 |
| `TestResume.test_docx` | 原有 | 通过 | 通过 |
| `TestResume.test_extract_only` | 原有 | 通过 | 通过 |
| `TestResume.test_form_owner_labels` | 新增 | 通过 | 通过 |
| `TestResume.test_ignore_family_and_reference_contacts` | 原有 | 通过 | 通过 |
| `TestResume.test_no_partial_claims` | 原有 | 通过 | 通过 |
| `TestResume.test_pdf` | 原有 | 通过 | 通过 |
| `TestResume.test_split_labels_and_unknown_sections` | 原有 | 通过 | 通过 |
| `TestResume.test_text` | 原有 | 通过 | 通过 |
| `TestResume.test_third_party_fields_same_line_and_multiline` | 新增 | 通过 | 通过 |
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
| `FormsTest.test_generic_history_union_requires_complete_detail` | 新增 | 通过 | 通过 |
| `FormsTest.test_guard_rejection` | 原有 | 通过 | 通过 |
| `FormsTest.test_hidden_fields_and_unknown_ownership_never_fall_back` | 新增 | 通过 | 通过 |
| `FormsTest.test_hosts` | 原有 | 通过 | 通过 |
| `FormsTest.test_login_endpoint` | 原有 | 通过 | 通过 |
| `FormsTest.test_mapping_rejects_credentials_and_unbound_controls` | 原有 | 通过 | 通过 |
| `FormsTest.test_policy` | 原有 | 通过 | 通过 |
| `FormsTest.test_sample` | 原有 | 通过 | 通过 |
| `FormsTest.test_synthetic_site` | 原有 | 通过 | 通过 |
| `FormsTest.test_unavailable_fields` | 原有 | 通过 | 通过 |
| `FormsTest.test_unexpected_payload` | 原有 | 通过 | 通过 |

**test_workflow.py**

| 用例 | 来源 | Chrome | Edge |
| --- | --- | --- | --- |
| `Cli.test_cli_defaults_redact_profile_and_require_online_flag` | 原有 | 通过 | 通过 |
| `Cli.test_demo_does_not_touch_selected_profile` | 原有 | 通过 | 通过 |
| `Journal.test_04_scoped_union_live_plan_and_changed_account` | 新增 | 通过 | 通过 |
| `Journal.test_05_external_company_late_binding_legacy_reopen` | 新增 | 通过 | 通过 |
| `Journal.test_06_alt_source_conflict_revoke_preserve_and_review` | 新增 | 通过 | 通过 |
| `Journal.test_10_live_timeout_never_retried` | 新增 | 通过 | 通过 |
| `Journal.test_10_retry_budget_survives_restart_explicit_preview_releases_hold` | 新增 | 通过 | 通过 |
| `Journal.test_10_watch_transient_recovers_only_failed_preview` | 新增 | 通过 | 通过 |
| `Journal.test_crash_after_guard_then_verify_without_second_click` | 原有 | 通过 | 通过 |
| `Journal.test_expiry_and_claim` | 原有 | 通过 | 通过 |
| `Journal.test_idle_backoff_ignores_heartbeat` | 原有 | 通过 | 通过 |
| `Journal.test_job_updates_invalidate_permission` | 原有 | 通过 | 通过 |
| `Journal.test_kernel_lock_crash_recovery_and_sql_rollback` | 原有 | 通过 | 通过 |
| `Journal.test_no_authorization_no_browser` | 原有 | 通过 | 通过 |
| `Journal.test_preflight_revocation_uses_fresh_connection` | 原有 | 通过 | 通过 |
| `Journal.test_private_paths` | 原有 | 通过 | 通过 |
| `Journal.test_profile_change_and_limit` | 原有 | 通过 | 通过 |
| `Journal.test_protect_cross_platform_and_reopen` | 原有 | 通过 | 通过 |
| `Journal.test_queue_isolation_and_progress` | 原有 | 通过 | 通过 |

</details>

## 安装、迁移与隐私

- 独立安装、重复安装、拒绝覆盖不同内容、标准库禁网演示和桌面编辑均纳入测试。桌面向导测试操作实际 Tk 控件，终审对话框使用模拟应答。未验证模型自动触发率。
- 合成流程覆盖虚构简历、来源线索、官网公告文本核对、个人中心保存与重开、撤销与再授权、申请附件、结果不明、关库重开及回读。模拟站点仅接收一次中心保存和一次申请。
- 另用 v0.2.0 源码实际生成明文、口令和 Windows DPAPI 三种虚构旧库。逐库升级并重复打开。资料、草稿、预演、原始申请行及加密版本值保持一致，旧回执可读，外部投递补齐单位后占用额度，旧授权清零。SQLite 完整性和外键检查通过。
- 发布清单包含 53 个源码文件，其中 28 个为可独立复制的 Skill 文件。使用 `tools/release.py` 扫描工作树、暂存区、提交及压缩包成员，检查个人标识、非示例邮箱、凭据、加密材料、设备路径、会话和非文本数据。Git 署名采用项目代称与保留示例域名。原审查附件、日志、数据库和浏览器配置不随包发布。
- 复现命令和打包规则见[贡献指南](../CONTRIBUTING.md)。首次打开旧库会撤销旧授权。请先关闭旧版前台任务并备份个人数据，勿让不同版本并发写入。资料保护范围详见[本地资料保护](../.agents/skills/campus-apply/references/privacy.md)。

## 本轮边界

- 展示过滤保护结构化字段和能识别的文字标签。自由文本中的无标签分数、复杂排版、第三方称谓和原始附件仍需人工复核。隐藏内容不会从资料库删除。
- 每名申请人使用独立目录。合并同一企业的跨渠道记录，不推断不同批次可重置额度。未知企业别名、未登记的外部申请或不可见的历史仍需本人核实。官网没有明确加载完成依据时不会自动继续。
- 详情缓存有时效，卡片无稳定日期时仍可能短暂过期。可要求从头刷新。历史岗位不因本轮筛选不再命中而自动删除。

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
