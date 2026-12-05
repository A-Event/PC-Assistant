"""Russian presentation for Stage 4 recommendations."""
LEVEL_LABELS={"critical":"Критический сигнал","warning":"Предупреждение"}

def format_recommendations(result):
    """Render ranked recommendations without implying automatic execution."""
    if not isinstance(result,dict): return "Контекстные рекомендации временно недоступны."
    status=result.get("status")
    if status=="insufficient_data": return "РЕКОМЕНДАЦИИ ПОКА НЕ ГОТОВЫ\nНедостаточно корректных данных для обоснованных действий. PC Assistant продолжает наблюдение."
    if status=="no_active_issues": return "СЕЙЧАС НЕТ АКТИВНЫХ РЕКОМЕНДАЦИЙ\nСерьёзных диагностических предупреждений, требующих действий, сейчас нет. Мониторинг продолжается."
    items=result.get("items",[])
    if not isinstance(items,(list,tuple)) or not items: return "РЕКОМЕНДАЦИИ ПОКА НЕДОСТУПНЫ\nДля текущих данных не удалось подобрать конкретные действия."
    lines=["ПОДХОДЯЩИЕ ДЕЙСТВИЯ"]
    for index,item in enumerate(items,start=1):
        if not isinstance(item,dict): continue
        level=LEVEL_LABELS.get(item.get("diagnostic_level"),"Диагностический сигнал")
        lines.extend(["",f"{index}. {item.get('title','Проверьте показатели')}",f"Основание: {level} — {item.get('diagnosis_title','диагностический сигнал')}.",f"Что сделать: {item.get('action','')}",f"Почему это подходит: {item.get('rationale','')}"])
        notes=item.get("context_notes",[])
        if isinstance(notes,(list,tuple)): lines.extend(f"Контекст: {note}" for note in notes if isinstance(note,str) and note.strip())
        if item.get("expected_result"): lines.append(f"Ожидаемый результат: {item['expected_result']}")
        if item.get("verification"): lines.append(f"Как проверить: {item['verification']}")
    lines.extend(["","PC Assistant ничего не меняет автоматически: решение и действия остаются за пользователем."])
    return "\n".join(lines)
