"""Deterministic, context-aware Stage 4 recommendation ranking."""
import math
from pc_assistant.stage4.recommendation_catalog import GENERIC_TEMPLATE, ISSUE_METRICS, ISSUE_PATTERNS, TEMPLATES

LEVEL_SCORE={"critical":300,"warning":200}
PRIORITY_SCORE={1:30,2:20,3:10}
CONFIDENCE_SCORE={"high":12,"medium":7,"low":2}
LOAD_LABELS={"low_load":"низкая нагрузка","moderate_load":"умеренная нагрузка","high_load":"высокая нагрузка"}
METRIC_LABELS={"cpu_percent":"CPU","ram_percent":"RAM","ram_available_gb":"доступная RAM","disk_free_gb":"свободное место на диске"}
PATTERN_LABELS={"high_cpu_usage":"высокая загрузка CPU","high_ram_usage":"высокое использование RAM","low_available_ram":"малый объём доступной RAM","high_disk_usage":"высокая занятость диска","low_disk_space":"малый объём свободного места"}

def _number(value,minimum=None,maximum=None):
    if isinstance(value,bool): return None
    try: number=float(value)
    except (TypeError,ValueError,OverflowError): return None
    if not math.isfinite(number): return None
    if minimum is not None and number<minimum: return None
    if maximum is not None and number>maximum: return None
    return number

def _text(value,limit=120):
    if not isinstance(value,str): return ""
    return " ".join(value.replace("\x00","").split())[:limit]

def _issue_id(diagnosis):
    value=diagnosis.get("issue_id")
    if isinstance(value,str) and value.strip(): return value.strip()
    return {"cpu":"cpu_pressure","ram":"ram_pressure","disk":"disk_space_pressure"}.get(diagnosis.get("category"),"unknown_issue")

def _fresh_processes(snapshot,now,max_age):
    empty={"by_cpu":[],"by_ram":[]}
    if not isinstance(snapshot,dict): return empty
    stamp=_number(snapshot.get("timestamp")); current=_number(now); age_limit=_number(max_age,minimum=0.0)
    if stamp is None or current is None or age_limit is None: return empty
    age=current-stamp
    if age < -1.0 or age > age_limit: return empty
    result={}
    for key,metric,upper in (("by_cpu","cpu_percent",1000.0),("by_ram","memory_mb",None)):
        rows=snapshot.get(key,[])
        if not isinstance(rows,(list,tuple)): rows=[]
        normalized=[]
        for row in rows:
            if not isinstance(row,dict): continue
            name=_text(row.get("name")); value=_number(row.get(metric),minimum=0.0,maximum=upper)
            if name and value is not None: normalized.append({"name":name,metric:value})
        result[key]=sorted(normalized,key=lambda item:item[metric],reverse=True)
    return result

def _history_notes(issue_id,history):
    if not isinstance(history,dict): return []
    wanted=set(ISSUE_PATTERNS.get(issue_id,()))
    system=history.get("system_patterns",{})
    windows=system.get("windows",{}) if isinstance(system,dict) else {}
    notes=[]
    for key,title in (("24h","за 24 часа"),("7d","за 7 дней")):
        window=windows.get(key,{}) if isinstance(windows,dict) else {}
        patterns=window.get("patterns",[]) if isinstance(window,dict) else []
        if not isinstance(patterns,(list,tuple)): continue
        for item in patterns:
            if not isinstance(item,dict): continue
            pattern=item.get("id") or item.get("pattern") or item.get("metric")
            confidence=item.get("confidence")
            if pattern in wanted and item.get("status")=="recurring" and confidence in ("medium","high"):
                word="высокая" if confidence=="high" else "средняя"
                notes.append(f"В истории {title} повторялось наблюдение: {PATTERN_LABELS.get(pattern,'повторяющийся показатель')} (уверенность исторического анализа — {word}).")
                break
    return notes

def _personal_notes(issue_id,personal):
    if not isinstance(personal,dict): return []
    source=personal.get("source",{})
    if isinstance(source,dict) and source.get("history_status")=="stale": return []
    comparison=personal.get("comparison",{})
    metrics=comparison.get("metrics",{}) if isinstance(comparison,dict) else {}
    if not isinstance(metrics,dict): return []
    context=LOAD_LABELS.get(comparison.get("context")) if isinstance(comparison,dict) else None
    notes=[]
    for metric,status in ISSUE_METRICS.get(issue_id,()):
        item=metrics.get(metric,{})
        if not isinstance(item,dict) or item.get("status")!=status or item.get("confidence") not in ("medium","high"): continue
        difference=_number(item.get("difference"))
        if difference is None: continue
        direction="выше" if status=="higher_than_usual" else "ниже"
        unit=" ГиБ" if metric in ("ram_available_gb","disk_free_gb") else " п.п."
        suffix=f" при контексте «{context}»" if context else ""
        notes.append(f"По индивидуальной истории {METRIC_LABELS.get(metric,metric)} {direction} привычного уровня на {abs(difference):.1f}{unit}{suffix}.")
    return notes

def _load_note(load_context,personal):
    context=None; status=None
    if isinstance(load_context,dict):
        context=load_context.get("context"); status=load_context.get("tracker_status")
    if context not in LOAD_LABELS and isinstance(personal,dict):
        source=personal.get("source",{})
        if not isinstance(source,dict) or source.get("history_status")!="stale":
            classified=personal.get("load_context",{})
            if isinstance(classified,dict):
                context=classified.get("context"); status=classified.get("status")
    if context not in LOAD_LABELS or status not in (None,"stable","classified","ready"): return None
    return f"Текущий подтверждённый контекст нагрузки: {LOAD_LABELS[context]}."

def _score(diagnosis):
    return LEVEL_SCORE.get(diagnosis.get("level"),0)+PRIORITY_SCORE.get(diagnosis.get("priority"),0)+CONFIDENCE_SCORE.get(diagnosis.get("confidence"),0)

def _item(issue_id,diagnosis,template,score,notes):
    return {"recommendation_id":f"{issue_id}:{template['id']}","issue_id":issue_id,"diagnosis_title":_text(diagnosis.get("title"),160) or "Диагностический сигнал","diagnostic_level":diagnosis.get("level","warning"),"diagnostic_priority":diagnosis.get("priority",2),"diagnostic_confidence":diagnosis.get("confidence","low"),"score":score,"title":template["title"],"action":template["action"],"rationale":template["why"],"context_notes":list(notes),"expected_result":template["expected"],"verification":template["verify"],"evidence":_text(diagnosis.get("evidence"),500)}

def _process_items(issue_id,diagnosis,processes,score,notes):
    result=[]; cpu=processes["by_cpu"]; ram=processes["by_ram"]
    if issue_id=="cpu_pressure" and cpu and cpu[0]["cpu_percent"]>=5.0:
        item=cpu[0]; name=item["name"]; value=item["cpu_percent"]
        template={"id":"inspect_observed_cpu_process","title":f"Проверьте вклад процесса {name} в нагрузку CPU","action":f"В актуальном снимке среди записанных процессов {name} показывает {value:.1f}% CPU. Проверьте, соответствует ли его активность выполняемой задаче.","why":"Это наблюдаемый вклад процесса в момент измерения, а не доказательство единственной причины нагрузки.","expected":"Вы сможете проверить, является ли активность приложения ожидаемой.","verify":"Сравните загрузку процесса и общую загрузку CPU в следующем снимке."}
        result.append(_item(issue_id,diagnosis,template,score+3,notes))
    if issue_id=="ram_pressure" and ram and ram[0]["memory_mb"]>=128.0:
        item=ram[0]; name=item["name"]; value=item["memory_mb"]
        template={"id":"inspect_observed_ram_process","title":f"Проверьте потребление RAM процессом {name}","action":f"В актуальном снимке среди записанных процессов {name} использует {value:.0f} МБ RAM. Проверьте, нужна ли выполняемая задача; закрывайте только знакомые и ненужные вам приложения.","why":"Это наибольший объём среди записанных процессов в текущем снимке, но не доказательство неисправности или единственной причины нехватки RAM.","expected":"Если приложение больше не нужно и его безопасно закрыть, доступная RAM может увеличиться.","verify":"Повторно проверьте доступную RAM и потребление этого процесса."}
        result.append(_item(issue_id,diagnosis,template,score+3,notes))
    if issue_id in ("joint_resource_growth","combined_resource_pressure"):
        cpu_by={x["name"]:x for x in cpu}; ram_by={x["name"]:x for x in ram}; common=set(cpu_by).intersection(ram_by)
        if common:
            name=max(common,key=lambda key:cpu_by[key]["cpu_percent"]+ram_by[key]["memory_mb"]/100.0)
            cv=cpu_by[name]["cpu_percent"]; rv=ram_by[name]["memory_mb"]
            if cv>=5.0 or rv>=128.0:
                template={"id":"inspect_cross_resource_process","title":f"Сопоставьте нагрузку процесса {name}","action":f"В одном свежем снимке {name} присутствует среди заметных процессов по CPU ({cv:.1f}%) и RAM ({rv:.0f} МБ). Проверьте, соответствует ли это текущей задаче.","why":"Совпадение в двух списках помогает выбрать, что проверить первым, но не устанавливает причину нагрузки.","expected":"Вы сможете оценить вклад приложения сразу в два ресурса.","verify":"Сравните CPU и RAM этого процесса в следующем снимке."}
                result.append(_item(issue_id,diagnosis,template,score+3,notes))
    return result

def build_recommendations(diagnoses,process_snapshot=None,device_profile=None,load_context=None,historical_insights=None,personal_context=None,diagnostic_status=None,now_monotonic=None,process_max_age_seconds=2.5,max_items=5):
    """Build and rank safe next steps for existing Stage 1 warnings only."""
    if not isinstance(diagnoses,(list,tuple)): diagnoses=[]
    device_profile=device_profile if isinstance(device_profile,dict) else {}
    try: limit=min(10,max(1,int(max_items)))
    except (TypeError,ValueError,OverflowError): limit=5
    processes=_fresh_processes(process_snapshot,now_monotonic,process_max_age_seconds)
    active=[]; insufficient=False
    for diagnosis in diagnoses:
        if not isinstance(diagnosis,dict): continue
        issue=_issue_id(diagnosis)
        if issue=="insufficient_system_metrics": insufficient=True
        elif diagnosis.get("level") in ("warning","critical"): active.append((issue,diagnosis))
    if not active:
        if insufficient or diagnostic_status in ("collecting","insufficient_data"):
            return {"status":"insufficient_data","summary":"Для рекомендаций пока недостаточно корректных диагностических данных.","items":[],"source_warning_count":0}
        return {"status":"no_active_issues","summary":"Сейчас нет активных диагностических предупреждений, требующих действий.","items":[],"source_warning_count":0}
    items=[]; seen=set()
    for issue,diagnosis in active:
        score=_score(diagnosis); notes=[]
        notes.extend(_history_notes(issue,historical_insights)); notes.extend(_personal_notes(issue,personal_context))
        current_load_note=_load_note(load_context,personal_context)
        if current_load_note: notes.append(current_load_note)
        if issue=="ram_pressure":
            total=_number(device_profile.get("ram_total_gb"),minimum=0.1)
            if total is not None: notes.append(f"В профиле устройства указано {total:.1f} ГиБ установленной RAM.")
        if issue=="disk_space_pressure":
            drive=_text(device_profile.get("system_drive"),16)
            if drive: notes.append(f"Проверяется системный диск {drive}.")
        for template in TEMPLATES.get(issue,(GENERIC_TEMPLATE,)):
            item=_item(issue,diagnosis,template,score,notes)
            if item["recommendation_id"] not in seen: seen.add(item["recommendation_id"]); items.append(item)
        for item in _process_items(issue,diagnosis,processes,score,notes):
            if item["recommendation_id"] not in seen: seen.add(item["recommendation_id"]); items.append(item)
    items.sort(key=lambda item:(-item["score"],item["recommendation_id"]))
    items=items[:limit]
    return {"status":"available","summary":f"Подобрано рекомендаций: {len(items)}. Они основаны на активных предупреждениях и доступном контексте.","items":items,"source_warning_count":len(active)}
