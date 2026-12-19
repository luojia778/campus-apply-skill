# v0.4.2-alpha 验收口径

[兼容性矩阵](compatibility.md)按程序、客户端发现及模型会话分列。基线 v0.4.1-alpha 的 230 项原测试保持不变。新增测试核实只读查询不新建资料库、不维护授权、不改写明文及加密历史，遇到活动日志或损坏保守退出，并覆盖按需依赖与办公端离线提示。上轮 8 项测试，覆盖两个办公端直接调用、联网与浏览器拦截、环境替换、已知历史库、损坏库、待核状态、批准后历史变化和首次批准竞争。通过与跳过分别统计。Chromium 内核的合成表单和真实账号写入分开，不会用演示成功代替申请成功。

上轮安全问题的独立复现先使用相同虚构公告、模拟批准与隔离用户目录。旧版普通办公端命令会拦截，但绕过命令解析直接分派或调用核心会创建授权。新平台也可先绑定空库。修复后两种操作均拒绝，Codex 合法模拟授权保留。

使用 `requirements.txt` 安装测试依赖。在用户可用的临时目录设置 `CAMPUS_TEST_DESKTOP=1`，依次选择 `CAMPUS_TEST_BROWSER=chrome` 或 `msedge`，执行 `python -I -B -X utf8 -m unittest discover -s tests -v`。选项会启用独立桌面与无头浏览器测试。`python -I -B -X utf8 tools/check_load.py` 及其 `--user` 变体只检查 Codex 发现。`tools/release.py package` 从干净的本地提交生成版本包与校验清单。详细结果随本地交付物提供。独立复核脚本不进入公开仓库。

---

# v0.3.1-alpha 发布核对

本页先说明当前候选版的验收口径。下方历史记录仅代表相应旧版本。各浏览器的实际运行结果与候选提交编号保存在随包验收报告中。

- 从 v0.3.0 完整发布包复测 36 条行为，基线 13 条通过、23 条未达预期，含重复根因和一个安装兼容问题。保留原 180 项测试，授权夹具改用合成公告真实核实。历史脚本中两处直接导入的夹具也需补全凭据，不改变其预期。
- 新增验证覆盖资格不明时零请求、完整证据正向放行、两种关闭公告拒绝再授权、身份冲突、回执矛盾后仅复核、个人中心、升级缓存及跨页覆盖。旧探针的两项后续检查因不再产生凭据而不可达，使用独立阻断测试核实，不能把未执行的分支计为通过。
- 在 Windows 的独立测试目录中使用虚构数据和拦截路由，按顺序各跑一遍 Chrome 和 Edge。安装开发依赖后设置环境变量 CAMPUS_TEST_BROWSER 为 chrome 或 msedge、CAMPUS_TEST_DESKTOP 为 1，用 python -I -B -X utf8 -m unittest discover -s tests -v。跳过不算通过。
- 验收只对合成行为负责。未进行真实投递，未验证真实账号的登录、读写或应用外部回执。完整限制见[公开测试说明](alpha.md)。

---

# Campus Apply v0.3.0 验收记录

2026-12-19 · 本地候选版 · Windows / Python 3.11 · Apache-2.0

本轮从公开版 `f74432b` 恢复。对比仓库外的 v0.2.2 源码包、交接指纹与工作区状态，未覆盖其他工作。第一阶段本地提交 `6e7c76a`。以下“提交”指合成浏览器向内存路由提交虚构表单。真实招聘申请、真实账号修改、附件对外上传和 GitHub 发布均为零。

## 复核与修复

复核包 SHA-256 为 `0fa7d6777d8a5e2fdddf41f7584ee4689bbe27f713da1c373981993cc762ed08`。附件与包内报告逐字节一致。在仓库外检查成员类型、长度、路径和摘要。审查 Python 导入、模拟数据及其临时库、JS 读取和执行的表达式、浏览器临时配置和内存路由。未发现需要私人资料、凭据或真实申请的行为。仅对已审查的公开源码运行。原始脚本与日志保留在仓库外。

`independent_022_extra.py` 原件在基线通过 10/26，修复后 26/26。所有 16 个失败场景均复现，包括前次已记录的 5 项和 1 项实际 SQLite 状态迁移，不重复计数。这些结果证明有误判风险，不能据此推断发生过真实误投。

| 组 | 旧版失败 | v0.3.0 行为与证据 |
| --- | --- | --- |
| A · 回执 | 4，旧投递进度掩盖三个否定状态，冲突入账 | 当前状态与历史节点分离。冲突时仅一次模拟提交、零成功，保留 `verify_only` 和意图。后续只读确认一次，模拟提交仍一次。无关备注不阻断成功。见 `test_receipts.py` |
| B · 教育 | 2，证明免交误作免填、漏判高中至今 | 按分句和修饰对象检查发现、分步、终审时的完整履历要求。隐藏内容时中止并提示，不补造历史。仅最高学历、明确免填正常。见 `test_contract_scope.py` |
| C · 身份 | 2，同链接换编号、换企业仍有授权 | 只冻结可靠关联的旧记录，保留冲突、原编号和历史。过滤更新、跨连接、多候选均覆盖；原样刷新授权保留。终审时更换身份，授权与模拟提交均为零。见 `test_refresh.py` |
| D · 资格 | 3，硕士限定、已关闭及必过四级均通过 | 独立字段、正文、结构化事实交叉检查。明确不符拒绝，遗漏或冲突待核。优先、豁免和非任职描述有对照。入口核对 24 小时内的原文、来源和开放状态。见 `test_qualification.py` |
| E · 分页 | 1，第二页内容重复导致漏掉第三页 | JSON 第 1、2 页相同仍读取第 3 页，保留两个岗位，第 4 页空时结束。显式分页优先，异常循环保留断点并暂停。静态聚合链接的探测窗口与全量完成分开。见 `test_refresh.py` |
| F · 写入 | 3，删除、撤回、登录地址通过校验 | 申请与保存独立，核对业务路径、租户、岗位、字段、附件和实际请求。非法目标、终审时切换动作均未发出模拟申请，正常申请路径通过。旧版失败是校验放行，未执行真实删除或撤回。见 `test_contract_scope.py` |
| G · 编号 | 1，大小写变化仍生成证据 | 当前岗位编号按原始字符匹配。备注、回执、其他职位不能替代，正文变化不能沿用旧证据。见 `test_receipts.py` |

## 关键业务验收

- 早期外部 Python 13/13、29/29，JS 历史加载 4/4。与 26 项扩展复核分列。第三轮原 9 项已包含在扩展检查内。
- `browser_022.py` 原件在旧版 Chrome 复现 2 个失败、1 个正常对照。新版 Chrome 和 Edge 各 3/3。Edge 首次在受限环境启动失败，未计通过；更换为允许启动的独立临时环境后通过。只使用内存路由。
- 项目保留原 150 项。由于实际授权现要求明确开放，原加密端到端正常夹具增加 `open=True`，原断言全部保留。新增反例断言缺少开放状态不能进入真实授权。原测试没有撤掉或降低标准。
- 第一阶段 Chrome 干净副本 174/174，最终版 Edge 完整 180/180，最终版 Chrome 定向 30/30。浏览器与桌面测试显式启用，跳过不计成功。不同轮次不可相加作为独立场景数。
- 用户流程覆盖建档、资料确认、线索、原文复用、资格和预演、优先展示待核事项、撤销、中心重开、回执冲突及恢复。测试直接走命令与合成界面，未使用真实求职者或付费模型做自然语言评测。
- 三套由 v0.2.2 生成的临时库分别使用明文、Windows DPAPI、口令。首次迁移撤销旧授权，清除旧观察凭据，连续重开后核对资料、岗位、预演、申请、外部志愿、个人中心、事件摘要及回执，外键和完整性正常。历史成功记录没有追溯改判。
- 依赖来自本机离线包，使用独立虚拟环境并通过 `pip check`。原版 v0.2.2 升级保留旧版，重复安装识别当前版本，自定义修改拒绝覆盖。Codex 在隔离用户和项目目录通过 `skills/list` 发现 Skill，不发起模型请求。

## 真实网站只读观察

- 根据 [Greenhouse Job Board API](https://docs.greenhouse.io/job-board.html) 对一个公开招聘板发出一次匿名 GET。内存解析 11 条，关键词本地保留 1 条，自动符合资格 0 条。只验证列表读取，不提供该平台的写入功能。
- [Offer派](https://www.offerpai.com.cn/jobs) 的访客页面及部分筛选资源可读。独立浏览器观察到列表和计数查询返回 HTTP 500，未取得可验证的岗位结果，不报告零岗位。页面自身对列表和计数使用查询型 POST，未调用申请接口。未尝试绕过限制。无法判断是站点、网络链路或访客环境所致。
- 两家企业的飞书公开职位抽样在本机返回 HTTP 404。未确认是链接失效还是可访问性限制。本轮没有新增北森、Moka 真实站点通过结论。锦鲤仍限公开索引、获准保存的内容或获授权接口。
- Windows 原生验收。macOS、Linux 只做启动器和浏览器路径分支测试，本机没有可用的 Linux 发行版或 macOS 环境。没有把模拟分支计作原生运行。

## 复跑与边界

使用虚拟环境安装 `requirements.txt`，设置 `CAMPUS_TEST_BROWSER` 为 `chrome` 或 `msedge`，设置 `CAMPUS_TEST_DESKTOP=1`，顺序执行 `python -B -X utf8 -m unittest discover -s tests -v`。用 `python tools/check_load.py` 和 `python tools/check_load.py --user` 验证发现。外部复核脚本独立于源码包。

发布清单只收录经审阅的源码、虚构测试与文档。发布程序逐文件核对 Git、许可证、文件类型和隐私规则，对两个压缩包逐字节回读。敏感识别是规则扫描，不能保证检出任意隐私内容。原始附件、旧日志、临时目录、用户资料和数据库不在交付包内。

复杂资格、共享租户、自定义参数、验证码和无法唯一绑定的当前状态仍需人工核实。接口路径无法证明服务端的实际行为。预演不等于申请，任何账号写入仍须单独授权，未验证生产网站实投。扫描件需 OCR，旧 DOC 需另转 DOCX。历史验证记录保留在此前本地提交中。

## 逐项结果

同一场景跨浏览器运行只计一个项目测试。表内“—”表示该轮未选中。所有列均使用虚构资料。

<details>
<summary>test_contract_scope.py · 7 项</summary>

| 测试 | Edge 完整 | Chrome 第一阶段 | Chrome 最终复验 |
| --- | --- | --- | --- |
| `Contracts.test_application_and_resume_routes_are_not_interchangeable` | 通过 | 通过 | — |
| `Contracts.test_disallow_tenant_swap_or_lost_prefix` | 通过 | 通过 | — |
| `Contracts.test_education_clauses` | 通过 | 通过 | — |
| `Contracts.test_preview_rejects_drift_even_between_allowed_endpoints` | 通过 | 通过 | — |
| `Contracts.test_routed_post_rechecks_business_and_headers` | 通过 | 通过 | — |
| `DynamicContract.test_discovery_step_and_confirmation_recheck_education` | 通过 | 通过 | 通过 |
| `DynamicContract.test_final_operation_and_notice_change_before_intent` | 通过 | 通过 | 通过 |

</details>

<details>
<summary>test_coordination.py · 17 项</summary>

| 测试 | Edge 完整 | Chrome 第一阶段 | Chrome 最终复验 |
| --- | --- | --- | --- |
| `Local.test_changed_revision_cannot_rebind_editor` | 通过 | 通过 | — |
| `Local.test_conflict_while_setting_passphrase_cannot_overwrite_external_draft` | 通过 | 通过 | — |
| `Local.test_desktop_import_navigate_review_and_commit` | 通过 | 通过 | — |
| `Local.test_display_partial_update_and_reimport` | 通过 | 通过 | — |
| `Local.test_editor_migrates_draft_and_keeps_unsaved_changes` | 通过 | 通过 | — |
| `Local.test_official_cli_local_file_and_list_only` | 通过 | 通过 | — |
| `Local.test_plain_file_requires_acknowledgment_and_intro_adapts_to_actual_control` | 通过 | 通过 | — |
| `Local.test_preferred_major_and_conflicting_summary_retained_for_review` | 通过 | 通过 | — |
| `Local.test_profile_revision_stale_draft_preferences_and_privacy` | 通过 | 通过 | — |
| `Local.test_provider_resume_after_network_interruption` | 通过 | 通过 | — |
| `Local.test_public_index_local_screening_and_aliases` | 通过 | 通过 | — |
| `Local.test_public_visit_no_cross_host_signatures_or_writes` | 通过 | 通过 | — |
| `Local.test_review_requires_current_evidence_and_exact_corporate_identity` | 通过 | 通过 | — |
| `Local.test_source_backoff_independent_resume_and_lock` | 通过 | 通过 | — |
| `Local.test_third_party_import_requires_own_contacts_in_preview` | 通过 | 通过 | — |
| `Local.test_unfinished_claim_revoked_on_worker_recovery` | 通过 | 通过 | — |
| `Local.test_watch_incremental_reopen_stop_and_manual_retry` | 通过 | 通过 | — |

</details>

<details>
<summary>test_discovery.py · 20 项</summary>

| 测试 | Edge 完整 | Chrome 第一阶段 | Chrome 最终复验 |
| --- | --- | --- | --- |
| `Discovery.test_07_legacy_missing_label_and_expiry` | 通过 | 通过 | — |
| `Discovery.test_07_update_marker_changes_and_reset_refresh` | 通过 | 通过 | — |
| `Discovery.test_08_detail_priority_incomplete_evidence_and_remote_filter` | 通过 | 通过 | — |
| `Discovery.test_08_local_files_with_missing_jd_do_not_claim_mismatch` | 通过 | 通过 | — |
| `Discovery.test_08_only_detail_contains_keyword_and_major` | 通过 | 通过 | — |
| `Discovery.test_08_progress_survives_restart_reordering_and_changed_card` | 通过 | 通过 | — |
| `Discovery.test_browser_local_keyword_in_detail_only` | 通过 | 通过 | 通过 |
| `Discovery.test_committed_page_survives_interruption_and_filters_stay_local` | 通过 | 通过 | — |
| `Discovery.test_explicit_exclusions_ranges_and_ambiguous_compounds` | 通过 | 通过 | — |
| `Discovery.test_full_browser_select_scroll_detail_return` | 通过 | 通过 | 通过 |
| `Discovery.test_no_cross_site_or_mutations` | 通过 | 通过 | — |
| `Discovery.test_no_jinli_network_or_sensitive_terms` | 通过 | 通过 | — |
| `Discovery.test_partial_details_and_unavailable_fields_are_not_negative_evidence` | 通过 | 通过 | — |
| `Discovery.test_provider_repeating_without_end_marker_respects_page_budget` | 通过 | 通过 | — |
| `Discovery.test_same_page_budget_and_following_page_interruption` | 通过 | 通过 | — |
| `Discovery.test_saved_pages_resume_incremental_and_filter` | 通过 | 通过 | — |
| `Discovery.test_saved_text_deduplicated_across_platforms` | 通过 | 通过 | — |
| `Discovery.test_shared_list_url_is_not_a_job_id` | 通过 | 通过 | — |
| `Discovery.test_user_pasted_visible_cards` | 通过 | 通过 | — |
| `Discovery.test_weak_cards_are_page_scoped_and_identical_lists_do_not_end_search` | 通过 | 通过 | — |

</details>

<details>
<summary>test_handoff.py · 6 项</summary>

| 测试 | Edge 完整 | Chrome 第一阶段 | Chrome 最终复验 |
| --- | --- | --- | --- |
| `Handoff.test_conversation_to_local_preview_and_readonly_handoff` | 通过 | — | 通过 |
| `Handoff.test_official_board_never_accepts_arbitrary_links_or_grants_eligibility` | 通过 | — | 通过 |
| `Handoff.test_pending_intent_precedes_new_work_without_disclosing_receipts` | 通过 | — | 通过 |
| `Handoff.test_platform_detection_is_local` | 通过 | — | 通过 |
| `Handoff.test_unmodified_install_preserves_local_customizations` | 通过 | — | 通过 |
| `Handoff.test_visitor_query_boundaries_and_incomplete_page` | 通过 | — | 通过 |

</details>

<details>
<summary>test_jobs.py · 15 项</summary>

| 测试 | Edge 完整 | Chrome 第一阶段 | Chrome 最终复验 |
| --- | --- | --- | --- |
| `Listings.test_aggregators_never_pass_as_issuer` | 通过 | 通过 | — |
| `Listings.test_ambiguous_or_contradictory_conditions_and_untrusted_feed` | 通过 | 通过 | — |
| `Listings.test_bad_rows_and_links_do_not_block_valid_entries` | 通过 | 通过 | — |
| `Listings.test_bind_list_without_city_or_with_city_options` | 通过 | 通过 | — |
| `Listings.test_binding_does_not_override_conflicts` | 通过 | 通过 | — |
| `Listings.test_hard_preferred_optional_and_unknown` | 通过 | 通过 | — |
| `Listings.test_identifiers_keep_separators_and_case_even_with_identical_titles` | 通过 | 通过 | — |
| `Listings.test_incremental_scan_filters_and_restart` | 通过 | 通过 | — |
| `Listings.test_page_failure_does_not_lose_previous_progress` | 通过 | 通过 | — |
| `Listings.test_platform_links_only_and_official_resolution` | 通过 | 通过 | — |
| `Listings.test_public_jobposting_schema_is_a_lead_only` | 通过 | 通过 | — |
| `Listings.test_repeated_pages_and_refresh_of_resolved_leads` | 通过 | 通过 | — |
| `Listings.test_same_job_cross_platform_and_different_official_codes` | 通过 | 通过 | — |
| `Listings.test_same_link_changed_threshold_cannot_reuse_old_requirements` | 通过 | 通过 | — |
| `Listings.test_url_tracking_and_updated_jd` | 通过 | 通过 | — |

</details>

<details>
<summary>test_portals.py · 24 项</summary>

| 测试 | Edge 完整 | Chrome 第一阶段 | Chrome 最终复验 |
| --- | --- | --- | --- |
| `Authority.test_api_rejects_duplicate_nested_and_hidden_values` | 通过 | 通过 | — |
| `Authority.test_external_script_is_anonymous_pinned_and_blocked_after_entry` | 通过 | 通过 | — |
| `Authority.test_gui_confirmation_must_be_true` | 通过 | 通过 | — |
| `Authority.test_manual_login_limited_routes` | 通过 | 通过 | — |
| `Authority.test_same_origin_other_moka_tenant` | 通过 | 通过 | — |
| `Authority.test_third_party_and_unknown_pages` | 通过 | 通过 | — |
| `SyntheticPortals.test_02_owner_blocks_beside_applicant` | 通过 | 通过 | — |
| `SyntheticPortals.test_03_async_empty_then_same_role_no_post` | 通过 | 通过 | — |
| `SyntheticPortals.test_03_final_check_rejects_loading_partial_and_contradiction` | 通过 | 通过 | — |
| `SyntheticPortals.test_03_loaded_empty_dynamic_history_and_remaining_quota` | 通过 | 通过 | — |
| `SyntheticPortals.test_04_distinct_choices_full_and_exact_overlap_can_apply` | 通过 | 通过 | — |
| `SyntheticPortals.test_beisen_phoenix_multipart_and_receipt` | 通过 | 通过 | — |
| `SyntheticPortals.test_encrypted_offline_journey_with_reopen_and_reconciliation` | 通过 | 通过 | 通过 |
| `SyntheticPortals.test_feishu_semi_json_and_uncertain_result` | 通过 | 通过 | — |
| `SyntheticPortals.test_filtered_closure_during_final_review_invalidates_grant` | 通过 | 通过 | — |
| `SyntheticPortals.test_full_education_notice_requires_review_if_filtered` | 通过 | 通过 | — |
| `SyntheticPortals.test_history_marker_must_belong_to_history_not_navigation` | 通过 | 通过 | — |
| `SyntheticPortals.test_identity_challenge_contract_and_cancellation` | 通过 | 通过 | — |
| `SyntheticPortals.test_misplaced_code_and_placeholder_stay_pending_then_verify_once` | 通过 | 通过 | — |
| `SyntheticPortals.test_moka_repeated_fields_and_independent_center` | 通过 | 通过 | — |
| `SyntheticPortals.test_nested_counsellor_group_does_not_borrow_applicant_data` | 通过 | 通过 | — |
| `SyntheticPortals.test_recheck_identity_and_grant_after_final_confirmation` | 通过 | 通过 | — |
| `SyntheticPortals.test_school_level_binding_and_full_history_notice` | 通过 | 通过 | — |
| `SyntheticPortals.test_select_codes_match_labels_and_block_code_drift` | 通过 | 通过 | — |

</details>

<details>
<summary>test_qualification.py · 5 项</summary>

| 测试 | Edge 完整 | Chrome 第一阶段 | Chrome 最终复验 |
| --- | --- | --- | --- |
| `Announcements.test_announcement_change_revokes_approval_before_intent` | 通过 | 通过 | 通过 |
| `Announcements.test_blank_requirements_need_explicit_review_and_no_missing_thresholds` | 通过 | 通过 | 通过 |
| `Announcements.test_degree_cohort_major_and_english_require_corresponding_facts` | 通过 | 通过 | 通过 |
| `Announcements.test_partial_or_conflicting_requirements_need_review` | 通过 | 通过 | 通过 |
| `Announcements.test_preferences_exemptions_and_business_language_are_not_barriers` | 通过 | 通过 | 通过 |

</details>

<details>
<summary>test_receipts.py · 5 项</summary>

| 测试 | Edge 完整 | Chrome 第一阶段 | Chrome 最终复验 |
| --- | --- | --- | --- |
| `CurrentReceipt.test_current_status_conflict_and_read_only_recovery` | 通过 | 通过 | 通过 |
| `CurrentReceipt.test_generic_selector_must_not_confirm_an_old_milestone` | 通过 | 通过 | 通过 |
| `Evidence.test_ambiguous_state_never_confirms_an_old_submission` | 通过 | 通过 | 通过 |
| `Evidence.test_complete_notice_is_required_and_changed_notice_revokes_review` | 通过 | 通过 | 通过 |
| `Evidence.test_only_a_current_exact_job_id_can_bind_the_notice` | 通过 | 通过 | 通过 |

</details>

<details>
<summary>test_refresh.py · 7 项</summary>

| 测试 | Edge 完整 | Chrome 第一阶段 | Chrome 最终复验 |
| --- | --- | --- | --- |
| `Feeds.test_explicit_metadata_even_with_empty_intermediate_page` | 通过 | 通过 | 通过 |
| `Feeds.test_json_repeat_survives_restart_and_ends_normally` | 通过 | 通过 | 通过 |
| `Feeds.test_stuck_source_has_durable_bound` | 通过 | 通过 | 通过 |
| `FinalReview.test_new_employer_on_same_link_during_confirmation` | 通过 | 通过 | 通过 |
| `Refresh.test_filtered_change_on_another_connection_freezes_without_reauthorization` | 通过 | 通过 | 通过 |
| `Refresh.test_multi_candidate_link_and_code_conflict_preserves_history` | 通过 | 通过 | 通过 |
| `Refresh.test_unreviewed_import_cannot_authorize_and_evidence_expires` | 通过 | 通过 | 通过 |

</details>

<details>
<summary>test_release.py · 6 项</summary>

| 测试 | Edge 完整 | Chrome 第一阶段 | Chrome 最终复验 |
| --- | --- | --- | --- |
| `Release.test_allowlist` | 通过 | 通过 | — |
| `Release.test_demo_offline_interaction_and_small_screens` | 通过 | 通过 | 通过 |
| `Release.test_isolated_installer_exact_copy_no_unreviewed_files_or_overwrite` | 通过 | 通过 | — |
| `Release.test_metadata` | 通过 | 通过 | — |
| `Release.test_rules` | 通过 | 通过 | — |
| `Release.test_standalone_without_site_packages` | 通过 | 通过 | — |

</details>

<details>
<summary>test_resume.py · 18 项</summary>

| 测试 | Edge 完整 | Chrome 第一阶段 | Chrome 最终复验 |
| --- | --- | --- | --- |
| `TestResume.test_associate_fallback_and_display_validation` | 通过 | 通过 | — |
| `TestResume.test_bad_fields` | 通过 | 通过 | — |
| `TestResume.test_blank_or_unrecognized` | 通过 | 通过 | — |
| `TestResume.test_both_contact_orders_and_owner_reset` | 通过 | 通过 | — |
| `TestResume.test_corrupt_or_unsupported` | 通过 | 通过 | — |
| `TestResume.test_display_does_not_change_stored_facts` | 通过 | 通过 | — |
| `TestResume.test_docx` | 通过 | 通过 | — |
| `TestResume.test_extract_only` | 通过 | 通过 | — |
| `TestResume.test_form_owner_labels` | 通过 | 通过 | — |
| `TestResume.test_ignore_family_and_reference_contacts` | 通过 | 通过 | — |
| `TestResume.test_nested_generic_headings_do_not_release_third_party_contact` | 通过 | 通过 | — |
| `TestResume.test_no_partial_claims` | 通过 | 通过 | — |
| `TestResume.test_normalized_gpa_labels_filtered_without_changing_fact_store` | 通过 | 通过 | — |
| `TestResume.test_pdf` | 通过 | 通过 | — |
| `TestResume.test_split_labels_and_unknown_sections` | 通过 | 通过 | — |
| `TestResume.test_text` | 通过 | 通过 | — |
| `TestResume.test_third_party_fields_same_line_and_multiline` | 通过 | 通过 | — |
| `TestResume.test_unknowns_and_conflicts` | 通过 | 通过 | — |

</details>

<details>
<summary>test_vault.py · 9 项</summary>

| 测试 | Edge 完整 | Chrome 第一阶段 | Chrome 最终复验 |
| --- | --- | --- | --- |
| `VaultTests.test_cancel_and_mismatch` | 通过 | 通过 | — |
| `VaultTests.test_current_user_dpapi` | 通过 | 通过 | — |
| `VaultTests.test_ledger_and_files` | 通过 | 通过 | — |
| `VaultTests.test_migrate_and_reopen` | 通过 | 通过 | — |
| `VaultTests.test_missing_library_and_terminal` | 通过 | 通过 | — |
| `VaultTests.test_plain_and_explicit_consent` | 通过 | 通过 | — |
| `VaultTests.test_rollback` | 通过 | 通过 | — |
| `VaultTests.test_stale_client_and_missing_metadata` | 通过 | 通过 | — |
| `VaultTests.test_wrong_passphrase_and_tamper` | 通过 | 通过 | — |

</details>

<details>
<summary>test_webforms.py · 17 项</summary>

| 测试 | Edge 完整 | Chrome 第一阶段 | Chrome 最终复验 |
| --- | --- | --- | --- |
| `FormsTest.test_attachments` | 通过 | 通过 | — |
| `FormsTest.test_gate_before_browser` | 通过 | 通过 | — |
| `FormsTest.test_generic_history_union_requires_complete_detail` | 通过 | 通过 | — |
| `FormsTest.test_generic_receipt_placeholders_and_wrong_code` | 通过 | 通过 | — |
| `FormsTest.test_guard_rejection` | 通过 | 通过 | — |
| `FormsTest.test_hidden_fields_and_unknown_ownership_never_fall_back` | 通过 | 通过 | — |
| `FormsTest.test_history_wording_and_negative_controls` | 通过 | 通过 | — |
| `FormsTest.test_hosts` | 通过 | 通过 | — |
| `FormsTest.test_login_endpoint` | 通过 | 通过 | — |
| `FormsTest.test_mapping_rejects_credentials_and_unbound_controls` | 通过 | 通过 | — |
| `FormsTest.test_named_education_and_final_display_filter` | 通过 | 通过 | — |
| `FormsTest.test_policy` | 通过 | 通过 | — |
| `FormsTest.test_raw_identifiers_cannot_collapse_case_or_separator` | 通过 | 通过 | — |
| `FormsTest.test_sample` | 通过 | 通过 | — |
| `FormsTest.test_synthetic_site` | 通过 | 通过 | 通过 |
| `FormsTest.test_unavailable_fields` | 通过 | 通过 | — |
| `FormsTest.test_unexpected_payload` | 通过 | 通过 | — |

</details>

<details>
<summary>test_workflow.py · 24 项</summary>

| 测试 | Edge 完整 | Chrome 第一阶段 | Chrome 最终复验 |
| --- | --- | --- | --- |
| `Cli.test_cli_defaults_redact_profile_and_require_online_flag` | 通过 | 通过 | — |
| `Cli.test_demo_does_not_touch_selected_profile` | 通过 | 通过 | — |
| `Journal.test_04_scoped_union_live_plan_and_changed_account` | 通过 | 通过 | — |
| `Journal.test_05_external_company_late_binding_legacy_reopen` | 通过 | 通过 | — |
| `Journal.test_06_alt_source_conflict_revoke_preserve_and_review` | 通过 | 通过 | — |
| `Journal.test_10_live_timeout_never_retried` | 通过 | 通过 | — |
| `Journal.test_10_retry_budget_survives_restart_explicit_preview_releases_hold` | 通过 | 通过 | — |
| `Journal.test_10_watch_transient_recovers_only_failed_preview` | 通过 | 通过 | — |
| `Journal.test_crash_after_guard_then_verify_without_second_click` | 通过 | 通过 | — |
| `Journal.test_expiry_and_claim` | 通过 | 通过 | — |
| `Journal.test_explicit_employer_closure_blocks_existing_authority` | 通过 | 通过 | — |
| `Journal.test_filtered_update_requires_exact_identity_to_revoke` | 通过 | 通过 | — |
| `Journal.test_idle_backoff_ignores_heartbeat` | 通过 | 通过 | — |
| `Journal.test_index_and_saved_filters_do_not_hide_stale_evidence` | 通过 | 通过 | — |
| `Journal.test_job_updates_invalidate_permission` | 通过 | 通过 | — |
| `Journal.test_kernel_lock_crash_recovery_and_sql_rollback` | 通过 | 通过 | — |
| `Journal.test_no_authorization_no_browser` | 通过 | 通过 | — |
| `Journal.test_preflight_revocation_uses_fresh_connection` | 通过 | 通过 | — |
| `Journal.test_private_paths` | 通过 | 通过 | — |
| `Journal.test_profile_change_and_limit` | 通过 | 通过 | — |
| `Journal.test_protect_cross_platform_and_reopen` | 通过 | 通过 | — |
| `Journal.test_queue_isolation_and_progress` | 通过 | 通过 | — |
| `Journal.test_remote_requirement_change_is_evidence_only` | 通过 | 通过 | — |
| `Journal.test_upgrade_separated_code_keys_and_history_preservation` | 通过 | 通过 | — |

</details>

### 扩展复核 26 项

| 原件场景 | v0.2.2 | v0.3.0 |
| --- | --- | --- |
| A0 successful receipt | PASS | PASS |
| A1 conflicting status 未投递 | FAIL | PASS |
| A1 conflicting status 未提交 | FAIL | PASS |
| A1 conflicting status 投递未成功 | FAIL | PASS |
| A2 draft | PASS | PASS |
| B 请填写最高学历 | PASS | PASS |
| B 不要求完整教育经历 | PASS | PASS |
| B 请从高中开始填写教育经历 | PASS | PASS |
| B 无需提供全部证明，但必须完整填写教育经历 | FAIL | PASS |
| B 请从高中至今逐条填写教育经历 | FAIL | PASS |
| C job_code grant and ready | FAIL | PASS |
| C company grant and ready | FAIL | PASS |
| C control grant and ready | PASS | PASS |
| A3 real SQLite transition conflict=False | PASS | PASS |
| A3 real SQLite transition conflict=True | FAIL | PASS |
| D0 matching degree | PASS | PASS |
| D1 no automatic eligibility | FAIL | PASS |
| D2 no automatic eligibility | FAIL | PASS |
| D3 no automatic eligibility | FAIL | PASS |
| E public feed later unique page retained | FAIL | PASS |
| F0 conventional apply accepted | PASS | PASS |
| F1 generic action /resume/delete | FAIL | PASS |
| F1 generic action /application/withdraw | FAIL | PASS |
| F1 generic action /auth/login | FAIL | PASS |
| G0 exact code evidence | PASS | PASS |
| G1 case-changed code evidence | FAIL | PASS |
