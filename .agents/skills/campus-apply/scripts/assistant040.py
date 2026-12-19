"""Conservative local intents for short requests. Never run generated commands."""
import re

import jobs
import ledger
import workflow


def intent(text):
    if not isinstance(text, str) or not text.strip() or len(text) > 240 or re.search(r"[0-9]\s+[0-9]", text):
        return "help"
    value = re.sub(r"\s+", "", text.casefold())
    if any(term in value for term in ("示例", "演示", "虚构", "体验", "demo")):
        return "demo"
    if any(term in value for term in ("上传", "投递", "提交", "授权", "申请", "删除", "保存", "终审",
                                      "登录", "联网", "撤回", "submit", "apply", "approve")):
        return "help"
    if any(term in value for term in ("检查环境", "运行环境", "依赖", "安装", "doctor")):
        return "doctor"
    if any(term in value for term in ("继续", "接着", "上次", "进度", "待办", "brief")):
        return "brief"
    if any(term in value for term in ("筛选", "资格", "符合条件", "能投", "匹配")):
        return "screen"
    if re.fullmatch(r"(?:请|帮我)?(?:打开)?(?:本地)?(?:资料向导|建档向导|简历导入向导)", value):
        return "guide"
    if re.fullmatch(r"(?:请|帮我)?(?:在本地|离线|本地)?(?:预演|模拟填写)(?:岗位)?[1-9][0-9]{0,7}", value):
        return "preview"
    return "help"


def answer(text, db):
    kind = intent(text)
    if kind == "brief":
        return workflow.brief(db)
    if kind == "screen":
        if not ledger.status(db)["profile_revision"]:
            return {"next": "请先打开本地资料向导，核对并确认教育经历和求职偏好。"}
        profile = ledger.current(db)[1]
        return {"dry_run": True, "jobs": [dict(job_id=job["id"], title=job["title"],
                                                 **jobs.screen(profile, job))
                                          for job in jobs.all_jobs(db)]}
    if kind == "preview":
        jid = int(re.search(r"[0-9]+", text.replace(" ", ""))[0])
        return workflow.preview(db, jid)
    raise ValueError("请选择支持的本地操作")


HELP = {"next": "可说“用示例资料完成离线演示”“打开资料向导”“查看进度”“筛选岗位”或“预演岗位 1”。"
                "请勿粘贴隐私。此入口不联网、不授权、不提交。", "writes_requested": False}
