"""Quote information from the active Bactologix view for read-only chat requests."""
import re


def answer(message, snapshot):
    """Return visible text only for a request anchored to the current view."""
    message = message.casefold().strip()
    if not re.search(r'\b(?:read|show|summari[sz]e|what|which|tell|display|list|inspect|check)\b', message):
        return None
    text = snapshot.get('text')
    if not isinstance(text, str) or not text.strip():
        return None
    location = str(snapshot.get('location') or '')[:180]
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    heading = (location + ' ' + ' '.join(lines[:4])).casefold()
    explicit_view = re.search(r'\b(?:(?:this|the current) (?:page|screen|view|dialog|section)|'
                              r'on (?:my |the |this )?screen|on this page)\b', message)
    # For a named source, leave navigation to the planner until it is open.
    cues = (
        (r'\blogs?\b', r'\blogs?\b', r'\b(?:warn(?:ing)?|error|fail(?:ed|ure)?)\b'),
        (r'\b(?:results?|reports?)\b', r'\b(?:results?|reports?)\b', r'\b(?:result|coverage|report|status)\b'),
        (r'\b(?:run|job|queue) status\b', r'\b(?:jobs?|runs?|activity|progress|queue)\b', r'\b(?:queued|running|finished|failed|paused|draft|completed)\b'),
    )
    pattern = None
    for request, source, relevant in cues:
        if re.search(request, message) and re.search(source, heading):
            pattern = relevant
            break
    if not explicit_view and not pattern:
        return None
    # If a particular run is named, require that record to appear in the view.
    named_runs = re.findall(r'\brun-[a-z\d]+\b', message)
    if any(run not in text.casefold() for run in named_runs):
        return None
    if pattern and re.search(r'\b(?:summari[sz]e|warnings?|errors?|failed|status)\b', message):
        wanted = r'\b(?:warn(?:ing)?|error|fail(?:ed|ure)?)\b' if re.search(r'\b(?:warnings?|errors?|failed)\b', message) else pattern
        # Keep the preceding label with each match so that values retain context.
        selected = {j for i, line in enumerate(lines) if re.search(wanted, line, re.I)
                    for j in (max(0, i - 1), i)}
        if selected:
            lines = [lines[i] for i in sorted(selected)]
    excerpt = '\n'.join(lines)
    if len(excerpt) > 2000:
        excerpt = excerpt[:1999].rsplit(' ', 1)[0] + '…'
    return (f'From {location}\n' if location else 'From the current view\n') + excerpt
