"""Question paper generator for topic lists and text-based lesson PDFs."""

from __future__ import annotations

from collections import Counter
import json
import os
from pathlib import Path
import queue
import re
import socket
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from urllib import error as urllib_error
from urllib import request as urllib_request


COLORS = {
    "background": "#EDF2F8",
    "surface": "#FFFFFF",
    "text": "#1E293B",
    "secondary": "#526075",
    "muted": "#64748B",
    "border": "#D2DCE9",
    "accent": "#0D9488",
    "accent_hover": "#0F766E",
    "tint": "#E4F4F2",
    "button": "#E8F1F0",
    "button_hover": "#D5E6E3",
}

STOP_WORDS = {
    "about", "after", "also", "among", "because", "been", "being", "between",
    "could", "does", "during", "each", "from", "have", "into", "more", "most",
    "other", "over", "such", "than", "that", "their", "them", "there", "these",
    "they", "this", "those", "through", "under", "using", "very", "which",
    "while", "with", "would", "your", "what", "when", "where", "will",
}

FILL_IN_FALLBACKS = (
    "One defining feature of {topic} is ________.",
    "An important application of {topic} is ________.",
    "The main purpose of {topic} is ________.",
    "One key term associated with {topic} is ________.",
)

# Question "kinds" rotated across Q2-Q5 so a single topic still yields varied types.
QUESTION_KINDS = ("definition", "operation", "application", "cause_effect", "fact", "components", "ordering", "event")

# ---------------------------------------------------------------------------
# DCME C-23 Curriculum (V Semester) - Andhra Pradesh SBTET
# Pre-populated course / class / subject / topic choices for dropdowns.
# ---------------------------------------------------------------------------
DCME_COURSE = "Diploma in Computer Engineering (DCME)"
DCME_CLASS = "5th Semester"

DCME_SUBJECTS = {
    "CM-501 Industrial Management and Entrepreneurship": (
        "Principles of Management",
        "Functions of Management",
        "Entrepreneurship",
        "Project Formulation",
        "Sources of Finance",
        "Business Plan Preparation",
        "MSME and Government Schemes",
        "Cost Estimation",
        "Break-even Analysis",
        "Quality Management",
    ),
    "CM-502 Big Data & Cloud Computing": (
        "Introduction to Big Data",
        "Hadoop Ecosystem",
        "HDFS and MapReduce",
        "NoSQL Databases",
        "Cloud Computing Models",
        "Virtualization",
        "Cloud Deployment Models",
        "AWS Services",
        "Cloud Security",
        "Big Data Analytics",
    ),
    "CM-503 Android Programming": (
        "Android Architecture",
        "Activity Lifecycle",
        "Intents and Intent Filters",
        "User Interface Design",
        "Fragments",
        "Data Storage (SQLite, SharedPreferences)",
        "Services and Broadcast Receivers",
        "Content Providers",
        "Google Maps Integration",
        "Publishing to Play Store",
    ),
    "CM-504 Internet Of Things": (
        "IoT Architecture",
        "Sensors and Actuators",
        "Microcontrollers (Arduino, Raspberry Pi)",
        "Communication Protocols (MQTT, CoAP, HTTP)",
        "Cloud IoT Platforms",
        "Smart Home Automation",
        "Industrial IoT",
        "IoT Security",
        "Embedded C Programming",
        "Edge Computing",
    ),
    "CM-505 Python programming": (
        "Python Basics and Syntax",
        "Control Flow and Loops",
        "Functions and Modules",
        "Object-Oriented Programming",
        "File Handling",
        "Exception Handling",
        "Data Structures (Lists, Tuples, Dictionaries, Sets)",
        "Regular Expressions",
        "Working with Libraries (NumPy, Pandas)",
        "Python for Web Development",
    ),
}

DIFFICULTY_LEVELS = ("Easy", "Medium", "Hard")

# Local models on modest laptops can take well over a minute to answer.
OLLAMA_TIMEOUT_SECONDS = 180


def parse_topics(raw_topics: str) -> list[str]:
    """Split topics entered as comma-, semicolon-, or newline-separated text."""
    topics = []
    seen = set()
    for item in re.split(r"[,;\n]+", raw_topics):
        topic = item.strip().strip("-* \t")
        normalized = topic.casefold()
        if topic and normalized not in seen:
            topics.append(topic)
            seen.add(normalized)
    return topics


def extract_pdf_text(pdf_paths: tuple[str, ...] | list[str]) -> str:
    """Read selectable text from local PDFs; scanned PDFs require OCR."""
    if not pdf_paths:
        return ""

    try:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError
    except ImportError as exc:
        raise RuntimeError(
            "PDF support is not installed. Run: python -m pip install -r requirements.txt"
        ) from exc

    extracted = []
    for pdf_path in pdf_paths:
        try:
            reader = PdfReader(pdf_path)
        except (OSError, PdfReadError) as exc:
            raise ValueError(f"Could not read PDF '{Path(pdf_path).name}': {exc}") from exc

        text = "\n".join(page.extract_text() or "" for page in reader.pages).strip()
        if not text:
            raise ValueError(
                f"No selectable text was found in '{Path(pdf_path).name}'. "
                "Scanned PDFs are not supported by this demo."
            )
        extracted.append(text)

    return "\n\n".join(extracted)


def extract_topics(source_text: str, limit: int = 8) -> list[str]:
    """Suggest topics from headings and frequent content words in PDF text."""
    headings = []
    for line in source_text.splitlines():
        candidate = re.sub(r"\s+", " ", line).strip(" \t-:")
        words = candidate.split()
        if (
            1 <= len(words) <= 6
            and len(candidate) >= 4
            and not re.search(r"[.!?]$", candidate)
            and not re.fullmatch(r"[\d\s./-]+", candidate)
        ):
            headings.append(candidate)

    suggestions = []
    seen = set()
    for heading in headings:
        normalized = heading.casefold()
        if normalized not in seen:
            seen.add(normalized)
            suggestions.append(heading)
        if len(suggestions) == limit:
            return suggestions

    words = re.findall(r"\b[A-Za-z][A-Za-z'-]{3,}\b", source_text)
    frequencies = Counter(
        word.casefold()
        for word in words
        if word.casefold() not in STOP_WORDS and len(word) >= 5
    )
    for word, _count in frequencies.most_common(limit * 2):
        if word not in seen:
            seen.add(word)
            suggestions.append(word.capitalize())
        if len(suggestions) == limit:
            break
    return suggestions


def _ollama_question_schema(include_programming: bool) -> dict:
    properties = {
        "short_questions": {
            "type": "array",
            "items": {
                "type": "string",
                "description": (
                    "A distinct written-answer question, never a request to code, "
                    "write a program, or implement an algorithm."
                ),
            },
            "minItems": 4,
            "maxItems": 4,
        },
    }
    required = ["short_questions"]
    if not include_programming:
        properties["long_questions"] = {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "a": {"type": "string"},
                    "b": {"type": "string"},
                },
                "required": ["a", "b"],
                "additionalProperties": False,
            },
            "minItems": 3,
            "maxItems": 3,
        }
        required.append("long_questions")
    return {
        "type": "object",
        "properties": properties,
        "required": required,
        "additionalProperties": False,
    }


def generate_with_ollama(
    subject: str,
    course: str,
    duration: str,
    topics: list[str],
    source_text: str = "",
    difficulty: str = "Medium",
    include_programming: bool = False,
    programming_language: str = "Python",
    base_url: str = "",
    model: str = "",
    timeout: float = OLLAMA_TIMEOUT_SECONDS,
) -> str:
    """Generate questions locally, then format them into the fixed 40-mark paper."""
    subject = subject.strip()
    course = course.strip()
    duration = duration.strip()
    difficulty = difficulty.strip().title()
    programming_language = programming_language.strip()
    clean_topics = []
    seen_topics = set()
    for topic in topics:
        clean_topic = topic.strip()
        if clean_topic and clean_topic.casefold() not in seen_topics:
            clean_topics.append(clean_topic)
            seen_topics.add(clean_topic.casefold())

    if not subject or not course or not duration:
        raise ValueError("Please complete: Subject, Course / Class, and Duration.")
    if difficulty not in DIFFICULTY_LEVELS:
        raise ValueError(f"Choose a difficulty: {', '.join(DIFFICULTY_LEVELS)}.")
    if not clean_topics:
        raise ValueError("Enter topics or upload a PDF containing selectable lesson text.")
    if include_programming and not programming_language:
        raise ValueError("Enter a programming language or disable programming questions.")

    evidence_by_topic = _topic_evidence(source_text, clean_topics) if source_text else {}
    unmatched_topics = [
        topic for topic, evidence in evidence_by_topic.items() if not evidence
    ]
    if unmatched_topics:
        names = ", ".join(unmatched_topics)
        raise ValueError(
            f"These topics were not found in the lesson text: {names}. "
            "Check the names or upload lesson pages that cover them."
        )

    host = (
        base_url.strip()
        or os.getenv("OLLAMA_URL")
        or os.getenv("OLLAMA_HOST")
        or "http://localhost:11434"
    ).rstrip("/")
    ollama_model = model.strip() or os.getenv("OLLAMA_MODEL") or "llama3.2"
    source_excerpt = re.sub(r"\s+", " ", source_text).strip()[:12000]
    source_instruction = (
        "Base factual questions on this lesson text. Do not invent facts not supported "
        "by it:\n\n" + source_excerpt
        if source_excerpt
        else "No lesson text is available. Use accurate, standard subject knowledge."
    )
    programming_instruction = (
        "Do not create any Section B content; the application generates that section."
        if include_programming
        else "Do not include programming questions."
    )
    if include_programming:
        programming_instruction += (
            f" It will add {programming_language} coding choices there."
        )
    short_question_instruction = (
        "Write the four short_questions in this order: (1) apply a topic to a new "
        "scenario with a constraint; (2) diagnose a failure or counterexample; "
        "(3) compare two approaches using clear criteria; (4) evaluate a claim or "
        "design decision and justify a conclusion. Each must demand a different "
        "reasoning task."
        if difficulty == "Hard"
        else "Make the four short_questions distinct: include a concept explanation, "
        "an application example, a cause/effect or analysis question, and a comparison."
    )
    long_question_instruction = (
        "The application constructs Section B itself."
        if include_programming
        else "For the three long-question pairs, use different topics or concepts and "
        "task types; do not reuse the same wording or ask the same thing with synonyms."
    )
    prompt = (
        "Generate only question content for a mid-term exam. The application adds all "
        "numbering, marks, headings, and layout, so do not include question numbers, "
        "headings, marks, or extra questions in the values.\n"
        f"Subject: {subject}\n"
        f"Course / Class: {course}\n"
        f"Duration: {duration}\n"
        f"Difficulty: {difficulty}\n"
        f"Topics: {', '.join(clean_topics)}\n"
        f"{programming_instruction}\n\n"
        f"{source_instruction}\n\n"
        "Return JSON only, matching the required response schema. Include exactly four "
        "short_questions"
        f"{'. Do not return any long_questions' if include_programming else ', and three long_questions, each with keys a and b'}."
        " Each short question must be one clear, answerable "
        "3-mark written-answer question. Q2-Q5 must never be programming, coding, "
        "implementation, function-writing, or code questions. Do not ask students to "
        "write code or implement anything in these short questions.\n"
        f"{short_question_instruction}\n"
        f"{long_question_instruction}\n"
        "At Hard difficulty, require deeper reasoning with concrete constraints, "
        "evidence, trade-offs, counterexamples, or justified design decisions. Do not "
        "make all Hard questions generic 'analyze/evaluate' prompts. Every question "
        "must explicitly name at least one provided topic and stay directly about that "
        "topic. Distribute questions across the selected topics so each appears at "
        "least once; do not substitute unrelated concepts or generic subject questions. "
        "Keep every item accurate for the subject, chosen topics, and supplied lesson."
    )
    payload = json.dumps(
        {
            "model": ollama_model,
            "prompt": prompt,
            "stream": False,
            "format": _ollama_question_schema(include_programming),
            "options": {"temperature": 0.55},
        }
    ).encode("utf-8")
    request = urllib_request.Request(
        f"{host}/api/generate",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib_request.urlopen(request, timeout=timeout) as response:
            result = json.loads(response.read().decode("utf-8"))
    except urllib_error.HTTPError as exc:
        raise RuntimeError(
            f"Ollama returned HTTP {exc.code}. Check the Ollama model name and server."
        ) from exc
    except (TimeoutError, socket.timeout):
        raise RuntimeError(
            f"Ollama at {host} did not respond before the timeout."
        )
    except urllib_error.URLError as exc:
        raise RuntimeError(
            f"Could not connect to Ollama at {host}. Start Ollama and ensure it is running."
        ) from exc
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise RuntimeError("Ollama returned an invalid response.") from exc

    if not isinstance(result, dict):
        raise RuntimeError("Ollama returned an invalid response.")
    raw_questions = result.get("response")
    if not isinstance(raw_questions, str) or not raw_questions.strip():
        raise RuntimeError("Ollama did not generate a question paper.")
    try:
        questions = json.loads(raw_questions)
    except json.JSONDecodeError as exc:
        raise RuntimeError("Ollama returned invalid structured question data.") from exc

    if not isinstance(questions, dict):
        raise RuntimeError("Ollama returned invalid structured question data.")
    short_questions = questions.get("short_questions")
    long_questions = questions.get("long_questions")
    long_questions_valid = include_programming or (
        isinstance(long_questions, list)
        and len(long_questions) == 3
        and all(
            isinstance(item, dict)
            and all(
                isinstance(item.get(key), str) and item[key].strip()
                for key in ("a", "b")
            )
            for item in long_questions
        )
    )
    if (
        not isinstance(short_questions, list)
        or len(short_questions) != 4
        or not all(isinstance(item, str) and item.strip() for item in short_questions)
        or not long_questions_valid
    ):
        raise RuntimeError(
            "Ollama did not return exactly 4 short questions and the required Section B "
            "questions. Try again or use the built-in generator."
        )
    if any(_looks_like_programming_question(item) for item in short_questions):
        raise RuntimeError(
            "Ollama put a programming prompt in Q2-Q5. Try again or disable Ollama."
        )

    if include_programming:
        long_options = _build_long_options(
            clean_topics,
            evidence_by_topic,
            difficulty,
            True,
            programming_language,
        )
    else:
        long_options = [
            (item["a"].strip(), item["b"].strip())
            for item in long_questions
        ]
        if any(
            _looks_like_programming_question(question)
            for pair in long_options
            for question in pair
        ):
            raise RuntimeError(
                "Ollama returned a programming prompt although programming questions "
                "are disabled. Try again or use the built-in generator."
            )

    all_questions = [item.strip() for item in short_questions]
    if not include_programming:
        all_questions.extend(
            question for pair in long_options for question in pair
        )
    normalized_questions = [
        re.sub(r"\W+", " ", question.casefold()).strip()
        for question in all_questions
    ]
    if len(set(normalized_questions)) != len(normalized_questions):
        raise RuntimeError(
            "Ollama repeated a question. Try generating again or use the built-in generator."
        )
    return _format_midterm_paper(
        subject,
        course,
        duration,
        difficulty,
        _fill_in_questions(source_text, clean_topics),
        [item.strip() for item in short_questions],
        long_options,
    )


def _topic_pattern(topic: str) -> re.Pattern[str]:
    words = topic.split()
    last_word = words[-1]
    variants = {last_word}
    if last_word.casefold().endswith("ies"):
        variants.add(last_word[:-3] + "y")
    elif last_word.casefold().endswith("s") and not last_word.casefold().endswith("ss"):
        variants.add(last_word[:-1])
    else:
        variants.add(last_word + "s")
    last_pattern = "(?:" + "|".join(re.escape(word) for word in variants) + ")"
    prefix = r"\s+".join(re.escape(word) for word in words[:-1])
    prefix_pattern = prefix + r"\s+" if prefix else ""
    expression = r"\b" + prefix_pattern + last_pattern + r"\b"
    return re.compile(expression, re.IGNORECASE)


def _lesson_sentences(source_text: str) -> list[str]:
    return [
        re.sub(r"\s+", " ", sentence).strip()
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", source_text)
        if sentence.strip()
    ]


def _topic_evidence(source_text: str, topics: list[str]) -> dict[str, list[str]]:
    sentences = _lesson_sentences(source_text)
    evidence = {}
    for topic in topics:
        pattern = _topic_pattern(topic)
        matches = [
            sentence
            for sentence in sentences
            if len(sentence.split()) >= 6 and pattern.search(sentence)
        ]
        evidence[topic] = list(dict.fromkeys(matches))
    return evidence


def _evidence_excerpt(sentence: str, limit: int = 220) -> str:
    if len(sentence) <= limit:
        return sentence
    return sentence[: limit - 3].rsplit(" ", 1)[0] + "..."


def _operation_name(sentence: str | None) -> str:
    if not sentence:
        return "operation"
    match = re.search(
        r"\b(push|pop|enqueue|dequeue|insert|insertion|delete|deletion|remove|"
        r"search|sort|traverse|add|adds|removes|stores|retrieves)\b",
        sentence,
        re.IGNORECASE,
    )
    return match.group(0) if match else "operation"


def _evidence_kind(sentence: str) -> str:
    normalized = sentence.casefold()
    if re.search(
        r"\b(?:lifo|fifo|last\s+in\s*,?\s*first\s+out|first\s+in\s*,?\s*first\s+out)\b",
        normalized,
    ):
        return "ordering"
    if re.search(r"\b(?:consists of|contains|includes|composed of)\b", normalized):
        return "components"
    if re.search(r"\b(?:causes|leads to|results in|because|due to|therefore)\b", normalized):
        return "cause_effect"
    if re.search(r"\b(?:used for|used to|application of|applied to)\b", normalized):
        return "application"
    if re.search(
        r"\b(?:push|pop|enqueue|dequeue|insert|insertion|delete|deletion|remove|"
        r"search|sort|traverse|add|adds|removes|stores|retrieves)\b",
        normalized,
    ):
        return "operation"
    if re.search(
        r"\b(?:began|occurred|founded|established|introduced|discovered|invented)\b",
        normalized,
    ):
        return "event"
    if re.search(r"\b(?:is|are|was|were)\b", normalized):
        return "definition"
    return "fact"


def _short_question(
    topic: str,
    related_topic: str,
    evidence: str | None,
    index: int,
    difficulty: str,
    kind: str | None = None,
) -> str:
    if kind is None and evidence:
        kind = _evidence_kind(evidence)
    operation = _operation_name(evidence)

    kind_prompts = {
        "ordering": {
            "Easy": (
                "Which item is removed first from {topic}? Explain the ordering rule.",
                "State the order followed by {topic} and illustrate it with two items.",
                "What does the ordering rule of {topic} determine?",
                "Give a simple example showing the order in which {topic} handles items.",
            ),
            "Medium": (
                "Trace three operations on {topic} and explain how its ordering rule determines the result.",
                "Compare the ordering rule of {topic} with {related_topic} using an example.",
                "Apply the ordering rule of {topic} to a sequence of operations and show the final result.",
                "Explain why the ordering rule of {topic} matters in the lesson example.",
            ),
            "Hard": (
                "Analyze how the ordering rule of {topic} affects its use; compare it with {related_topic}.",
                "Evaluate a situation where the ordering rule of {topic} is unsuitable and justify an alternative.",
                "Predict the result of a complex sequence using {topic}, and explain each step.",
                "Assess the consequences of changing the ordering rule used by {topic}.",
            ),
        },
        "components": {
            "Easy": (
                "Name two components of {topic} and state the role of each.",
                "Identify a component of {topic} mentioned in the lesson.",
                "State how one component contributes to {topic}.",
                "List two parts of {topic} described in the lesson.",
            ),
            "Medium": (
                "Explain how the components of {topic} work together, using a lesson example.",
                "Describe what would happen if one component of {topic} changed.",
                "Explain the relationship between two components of {topic}.",
                "Apply the lesson's description of {topic} to a simple example.",
            ),
            "Hard": (
                "Evaluate how changing one component of {topic} would affect the whole system.",
                "Assess which component is most important to {topic} and justify your answer.",
                "Analyze a failure in one component of {topic} and explain its consequences.",
                "Propose an improvement to {topic} and justify it using the lesson.",
            ),
        },
        "operation": {
            "Easy": (
                "What does the {operation} operation do in {topic}?",
                "State the purpose of the {operation} operation in {topic}.",
                "Describe the result of performing {operation} on {topic}.",
                "Give a simple example of the {operation} operation in {topic}.",
            ),
            "Medium": (
                "Describe the {operation} operation in {topic} step by step and show its effect.",
                "Trace the {operation} operation on a suitable example of {topic}.",
                "Explain how the {operation} operation changes the state of {topic}.",
                "Apply the {operation} operation to a new case and explain the result.",
            ),
            "Hard": (
                "Analyze the edge cases of the {operation} operation in {topic} and explain their consequences.",
                "Evaluate the {operation} operation in {topic}; discuss failure cases and propose handling.",
                "Compare alternative ways to perform {operation} on {topic} and justify one.",
                "Assess the effect of repeated {operation} operations on {topic}, using a complex example.",
            ),
        },
        "cause_effect": {
            "Easy": (
                "State one cause and one effect related to {topic}.",
                "Identify an effect of {topic} described in the lesson.",
                "What factor leads to the result described for {topic}?",
                "Give one example of a cause or consequence of {topic}.",
            ),
            "Medium": (
                "Explain the cause-and-effect relationship involving {topic} described in the lesson.",
                "Analyze how one factor related to {topic} produces the stated consequence.",
                "Trace the sequence of causes and effects connected to {topic}.",
                "Explain the relationship between {topic} and its consequences using an example.",
            ),
            "Hard": (
                "Assess the relative importance of the causes and effects associated with {topic}.",
                "Evaluate whether the lesson provides sufficient evidence for the stated effect of {topic}.",
                "Compare two causes of {topic} and justify which had the greater impact.",
                "Develop a reasoned explanation of the long-term consequences of {topic}.",
            ),
        },
        "application": {
            "Easy": (
                "What is {topic} used for? Give one example from the lesson.",
                "Name one application of {topic} described in the lesson.",
                "State one situation in which {topic} is used.",
                "Explain the purpose of {topic} in one example.",
            ),
            "Medium": (
                "Explain why {topic} is suitable for the application discussed in the lesson.",
                "Apply {topic} to a new example similar to the one in the lesson.",
                "Explain how the application of {topic} produces the stated result.",
                "Compare two uses of {topic} and explain their differences.",
            ),
            "Hard": (
                "Evaluate the suitability and limitations of {topic} for the application in the lesson.",
                "Propose an alternative application of {topic} and justify its value.",
                "Assess the consequences of using {topic} in a different context.",
                "Critically compare the lesson's application of {topic} with an alternative.",
            ),
        },
        "event": {
            "Easy": (
                "State when or where the event related to {topic} took place.",
                "Name one important person or place connected to {topic}.",
                "State one key event associated with {topic}.",
                "Give one fact about the time period of {topic}.",
            ),
            "Medium": (
                "Explain the causes and consequences of the event related to {topic}.",
                "Describe how one event led to another in the history of {topic}.",
                "Explain the importance of a person or event connected to {topic}.",
                "Compare two events or stages associated with {topic}.",
            ),
            "Hard": (
                "Evaluate the significance of the event related to {topic}, using lesson evidence.",
                "Assess the relative importance of two causes of {topic}.",
                "Compare alternative interpretations of {topic} and justify one.",
                "Analyze the short- and long-term consequences of {topic}.",
            ),
        },
        "definition": {
            "Easy": (
                "Define {topic} and list two features given in the lesson.",
                "State the main purpose of {topic}.",
                "Give two characteristics of {topic} described in the lesson.",
                "Explain one key term used to describe {topic}.",
            ),
            "Medium": (
                "Explain how the defining features of {topic} distinguish it from {related_topic}.",
                "Explain the importance of two defining features of {topic}.",
                "Compare the lesson's definition of {topic} with {related_topic}.",
                "Apply the definition of {topic} to a suitable example.",
            ),
            "Hard": (
                "Evaluate the significance of the definition and features of {topic}, supporting your view with lesson facts.",
                "Assess whether the definition of {topic} covers its important characteristics.",
                "Compare competing explanations of {topic} and defend the better-supported one.",
                "Evaluate the importance of {topic} in the wider subject.",
            ),
        },
        "fact": {
            "Easy": (
                "State the key fact about {topic} explained in the lesson.",
                "Describe one important feature of {topic}.",
                "Give one example of {topic} from the lesson.",
                "Explain one key term associated with {topic}.",
            ),
            "Medium": (
                "Explain the importance of the lesson fact associated with {topic}.",
                "Describe how the lesson's fact about {topic} affects a related idea.",
                "Apply a fact about {topic} from the lesson to an example.",
                "Explain how two facts about {topic} are connected.",
            ),
            "Hard": (
                "Critically assess the lesson's claim about {topic} and support your conclusion.",
                "Evaluate the evidence supporting a claim about {topic}.",
                "Compare two claims about {topic} and justify which is stronger.",
                "Develop a reasoned conclusion about {topic} using lesson evidence.",
            ),
        },
    }

    if kind and kind in kind_prompts:
        return kind_prompts[kind][difficulty][index].format(
            topic=topic, related_topic=related_topic, evidence=evidence or "",
            operation=operation,
        )

    prompts = {
        "Easy": (
            "Define {topic} and state its key characteristics with a clear example.",
            "Explain the main purpose of {topic} and why it is important in this subject.",
            "Describe one fundamental operation of {topic} with a step-by-step illustration.",
            "State one practical application of {topic} and explain its relevance.",
        ),
        "Medium": (
            "Analyze the core principles of {topic} and explain how they are applied in real-world scenarios.",
            "Compare {topic} with {related_topic}, highlighting similarities and differences with examples.",
            "Apply an important concept from {topic} to solve a practical problem and explain the result.",
            "Explain how two key ideas within {topic} are interconnected and why that matters.",
        ),
        "Hard": (
            "Critically evaluate the significance of {topic}, using concrete examples and sound reasoning.",
            "Compare alternative interpretations or approaches to {topic} and defend the better one with justification.",
            "Assess the broader impact, benefits, and limitations of {topic}, citing relevant evidence.",
            "Develop and defend a reasoned argument about {topic}, addressing possible counterpoints.",
        ),
    }
    return prompts[difficulty][index].format(
        topic=topic, related_topic=related_topic
    )


def _programming_task(topic: str, difficulty: str) -> str:
    normalized_topic = topic.casefold()
    if "linked list" in normalized_topic:
        tasks = {
            "Easy": "create a linked list of integers and display its nodes",
            "Medium": "reverse a singly linked list and show the result",
            "Hard": "detect a cycle in a linked list and report its start, handling edge cases",
        }
    elif "stack" in normalized_topic:
        tasks = {
            "Easy": "implement push and pop for a small stack and display its top item",
            "Medium": "check whether an expression has balanced parentheses using a stack",
            "Hard": "evaluate a postfix expression and handle malformed input",
        }
    elif "queue" in normalized_topic:
        tasks = {
            "Easy": "implement enqueue and dequeue for a small queue",
            "Medium": "implement a circular queue with enqueue and dequeue operations",
            "Hard": "simulate a scheduling problem with a queue and handle priority and empty-queue cases",
        }
    elif "tree" in normalized_topic:
        tasks = {
            "Easy": "create a small binary tree and print its preorder traversal",
            "Medium": "insert values into a binary search tree and search for a target",
            "Hard": "validate a binary search tree and explain the time complexity",
        }
    elif "array" in normalized_topic:
        tasks = {
            "Easy": "read an array and compute its sum and maximum value",
            "Medium": "remove duplicate values from an array while preserving order",
            "Hard": "find the maximum-sum contiguous subarray and analyze its complexity",
        }
    elif "search" in normalized_topic:
        tasks = {
            "Easy": "search an array for a target value",
            "Medium": "implement binary search and handle a missing target",
            "Hard": "compare linear and binary search and report their time complexity",
        }
    elif "sort" in normalized_topic:
        tasks = {
            "Easy": "sort a short list of numbers and display the result",
            "Medium": "implement a sorting algorithm and test it on duplicate values",
            "Hard": "compare two sorting approaches by time and space complexity",
        }
    else:
        tasks = {
            "Easy": f"write a small program demonstrating a basic operation of {topic}",
            "Medium": f"solve a practical problem using the lesson's concept of {topic}",
            "Hard": f"design a solution using {topic}, handle edge cases, and analyze complexity",
        }
    return tasks[difficulty]


def _long_content_question(
    topic: str, related_topic: str, evidence: str | None, difficulty: str, kind: str | None = None
) -> str:
    if kind is None and evidence:
        kind = _evidence_kind(evidence)
    operation = _operation_name(evidence)
    prompts = {
        "ordering": {
            "Easy": "Explain the order followed by {topic}. Trace it using a worked example and show the result.",
            "Medium": "Trace a sequence involving {topic}, explain each result, and compare it with {related_topic}.",
            "Hard": "Analyze how the ordering rule of {topic} affects its use; compare alternatives and justify a conclusion.",
        },
        "components": {
            "Easy": "Describe the main components of {topic} and explain the role of each with an example.",
            "Medium": "Explain how the components of {topic} interact and analyze what happens if one changes.",
            "Hard": "Evaluate the importance of each component in {topic}; discuss consequences of changing or removing one.",
        },
        "operation": {
            "Easy": "Explain the {operation} operation in {topic}, show its effect with a worked example, and state its purpose.",
            "Medium": "Trace a sequence using {operation} in {topic}; explain the resulting state and how you would handle invalid input.",
            "Hard": "Analyze the {operation} operation in {topic}, including edge cases, failure handling, and alternatives.",
        },
        "cause_effect": {
            "Easy": "Explain one cause and two effects related to {topic}, using facts from the lesson.",
            "Medium": "Analyze the causal chain involving {topic} and support the links with lesson examples.",
            "Hard": "Evaluate the relative importance of causes and consequences associated with {topic}; justify your view.",
        },
        "application": {
            "Easy": "Describe an application of {topic} from the lesson and explain why it is used.",
            "Medium": "Analyze the suitability of {topic} for the application discussed in the lesson, using examples.",
            "Hard": "Evaluate the benefits and limitations of applying {topic} in the lesson's context and justify an alternative.",
        },
        "event": {
            "Easy": "Describe the event related to {topic}, including its time, place, and one consequence.",
            "Medium": "Analyze the causes and consequences of the event related to {topic}, supporting your answer with lesson facts.",
            "Hard": "Evaluate the significance of the event related to {topic}, weighing causes, consequences, and evidence.",
        },
        "definition": {
            "Easy": "Explain the definition and main features of {topic}, using an example from the lesson.",
            "Medium": "Analyze how the defining features of {topic} relate to each other and distinguish it from {related_topic}.",
            "Hard": "Critically evaluate the defining features and significance of {topic}; support your argument with lesson evidence.",
        },
        "fact": {
            "Easy": "Explain the main facts about {topic} from the lesson and give a supporting example.",
            "Medium": "Analyze the importance and implications of the lesson's main points about {topic}.",
            "Hard": "Critically evaluate the claims about {topic}, consider another perspective, and justify your conclusion.",
        },
    }
    return prompts[kind][difficulty].format(
        topic=topic, related_topic=related_topic, operation=operation
    )


def _long_question_options(
    topic: str,
    related_topic: str,
    evidence: str | None,
    related_evidence: str | None,
    difficulty: str,
    include_programming: bool,
    programming_language: str,
    programming_topic: str,
    kind: str | None = None,
) -> tuple[str, str]:
    question_related_topic = (
        related_topic
        if related_topic.casefold() != topic.casefold()
        else "a related concept"
    )
    if evidence or kind:
        option_a = _long_content_question(
            topic, question_related_topic, evidence, difficulty, kind=kind
        )
        theory_option_b = _long_content_question(
            related_topic,
            question_related_topic,
            related_evidence or evidence,
            difficulty,
            kind=kind,
        )
    else:
        theory_options = {
            "Easy": (
                f"Explain the main ideas and key facts in {topic}, supporting your answer "
                "with an example.",
                f"Describe the key facts and significance of {question_related_topic}.",
            ),
            "Medium": (
                f"Analyze the main factors, features, or consequences related to {topic}, "
                "using relevant examples.",
                f"Compare {question_related_topic} with {topic} and support the comparison with "
                "evidence or examples.",
            ),
            "Hard": (
                f"Critically evaluate the significance of {topic}, weigh different "
                "perspectives, and justify a conclusion with evidence.",
                f"Assess the broader impact and limitations of {question_related_topic}, using "
                "supporting evidence.",
            ),
        }
        option_a, theory_option_b = theory_options[difficulty]

    if not include_programming:
        return option_a, theory_option_b

    task = _programming_task(programming_topic, difficulty)
    if difficulty == "Easy":
        requirements = "include comments and show a sample run"
    elif difficulty == "Medium":
        requirements = "include modular logic and test normal and boundary cases"
    else:
        requirements = "justify the algorithm, handle edge cases, and analyze time and space complexity"

    context = (
        f'Using the lesson fact "{related_evidence}", '
        if related_evidence
        else ""
    )
    programming_option = (
        f"{context}Using {programming_topic}, write a {programming_language} "
        f"program to {task}; {requirements}."
    )
    return option_a, programming_option


def _looks_like_programming_question(question: str) -> bool:
    return bool(
        re.search(
            r"\bwrite\s+(?:a\s+)?(?:\w+\s+)?(?:program|function|class)\b|"
            r"\bwrite\s+code\b|\bprogram\s+to\b|"
            r"\bimplement\s+(?:a|an|the)\s+(?:program|function|class|"
            r"data structure|algorithm|stack|queue|tree|linked list)\b",
            question,
            re.IGNORECASE,
        )
    )


def _build_long_options(
    topics: list[str],
    evidence_by_topic: dict[str, list[str]],
    difficulty: str,
    include_programming: bool,
    programming_language: str,
) -> list[tuple[str, str]]:
    options = []
    # Rotate question kinds so Section B is not all the same type when evidence maps to one kind.
    long_kinds: list[str | None] = []
    for index in range(3):
        topic = topics[index % len(topics)]
        evidence = None
        if evidence_by_topic:
            ev_list = evidence_by_topic.get(topic, [])
            evidence = _evidence_excerpt(ev_list[index % len(ev_list)]) if ev_list else None
        long_kinds.append(_evidence_kind(evidence) if evidence else None)
    resolved = [k for k in long_kinds if k is not None]
    if resolved:
        if len(set(resolved)) == 1:
            base_kind = resolved[0]
            rotated = [base_kind]
            for k in QUESTION_KINDS:
                if k != base_kind and len(rotated) < 3:
                    rotated.append(k)
            long_kinds = rotated
    else:
        long_kinds = list(QUESTION_KINDS[:3])
    for index in range(3):
        topic = topics[index % len(topics)]
        programming_topic = topics[(index + 1) % len(topics)]
        evidence = None
        related_evidence = None
        if evidence_by_topic:
            evidence = _evidence_excerpt(
                evidence_by_topic[topic][index % len(evidence_by_topic[topic])]
            )
            related_evidence = _evidence_excerpt(
                evidence_by_topic[programming_topic][
                    (index + 1) % len(evidence_by_topic[programming_topic])
                ]
            )
        options.append(
            _long_question_options(
                topic,
                programming_topic,
                evidence,
                related_evidence,
                difficulty,
                include_programming,
                programming_language,
                programming_topic,
                kind=long_kinds[index],
            )
        )
    return options


def _fill_in_questions(source_text: str, topics: list[str]) -> list[str]:
    sentences = _lesson_sentences(source_text)
    questions = []
    used_sentences = set()
    ordered_topics = sorted(topics, key=len, reverse=True)

    for raw_sentence in sentences:
        sentence = re.sub(r"\s+", " ", raw_sentence).strip()
        if not 6 <= len(sentence.split()) <= 35:
            continue
        normalized = sentence.casefold()
        if normalized in used_sentences:
            continue

        masked = None
        for topic in ordered_topics:
            pattern = _topic_pattern(topic)
            if pattern.search(sentence):
                masked = pattern.sub("________", sentence, count=1)
                break

        if masked is None:
            candidates = [
                word
                for word in re.findall(r"\b[A-Za-z][A-Za-z'-]{3,}\b", sentence)
                if word.casefold() not in STOP_WORDS
            ]
            if not candidates:
                continue
            answer = max(candidates, key=len)
            masked = re.sub(
                rf"(?<!\w){re.escape(answer)}(?!\w)",
                "________",
                sentence,
                count=1,
                flags=re.IGNORECASE,
            )

        questions.append(masked)
        used_sentences.add(normalized)
        if len(questions) == 4:
            return questions

    for index in range(len(questions), 4):
        topic = topics[index % len(topics)]
        questions.append(FILL_IN_FALLBACKS[index].format(topic=topic))
    return questions[:4]


def _format_midterm_paper(
    subject: str,
    course: str,
    duration: str,
    difficulty: str,
    fill_questions: list[str],
    short_questions: list[str],
    long_options: list[tuple[str, str]],
) -> str:
    lines = [
        "=" * 76,
        "MID-TERM EXAMINATION",
        "",
        f"Subject: {subject}",
        f"Course / Class: {course}",
        f"Duration: {duration}    Maximum Marks: 40",
        f"Difficulty Level: {difficulty}",
        "",
        "Student Name: ______________________________    Roll No: ______________",
        "=" * 76,
        "",
        "INSTRUCTIONS",
        "1. Answer all questions in Section A.",
        "2. In Section B, answer either (a) or (b) for each question.",
        "3. Marks are shown against each question.",
        "",
        "SECTION A (16 MARKS)",
        "1. Fill in the blanks (4 x 1 = 4 marks):",
    ]
    lines.extend(
        f"   1({letter}) {question} [1 mark]"
        for letter, question in zip("abcd", fill_questions)
    )
    lines.extend(
        [
            "",
            "Answer questions 2 to 5 (4 x 3 = 12 marks):",
        ]
    )
    lines.extend(
        f"{number}. {question} [3 marks]"
        for number, question in enumerate(short_questions, start=2)
    )
    lines.extend(
        [
            "",
            "SECTION B (24 MARKS)",
            "Answer either (a) or (b) for each question (3 x 8 = 24 marks):",
        ]
    )
    for number, (option_a, option_b) in enumerate(long_options, start=6):
        lines.extend(
            [
                f"{number}. (a) {option_a} [8 marks]",
                "      OR",
                f"   (b) {option_b} [8 marks]",
            ]
        )
    lines.extend(["", "=" * 76, "END OF QUESTION PAPER", "=" * 76, ""])
    return "\n".join(lines)


def build_midterm_paper(
    subject: str,
    course: str,
    duration: str,
    topics: list[str],
    source_text: str = "",
    difficulty: str = "Medium",
    include_programming: bool = False,
    programming_language: str = "Python",
) -> str:
    """Create a difficulty-adjusted 40-mark paper with optional coding choices."""
    difficulty = difficulty.strip().title()
    if difficulty not in DIFFICULTY_LEVELS:
        raise ValueError(f"Choose a difficulty: {', '.join(DIFFICULTY_LEVELS)}.")
    programming_language = programming_language.strip()
    if include_programming and not programming_language:
        raise ValueError("Enter a programming language or disable programming questions.")

    details = {
        "Subject": subject.strip(),
        "Course / Class": course.strip(),
        "Duration": duration.strip(),
    }
    missing = [label for label, value in details.items() if not value]
    if missing:
        raise ValueError(f"Please complete: {', '.join(missing)}.")

    clean_topics = []
    seen_topics = set()
    for topic in topics:
        clean_topic = topic.strip()
        if clean_topic and clean_topic.casefold() not in seen_topics:
            clean_topics.append(clean_topic)
            seen_topics.add(clean_topic.casefold())
    if not clean_topics and source_text:
        clean_topics = extract_topics(source_text)
    if not clean_topics:
        raise ValueError("Enter topics or upload a PDF containing selectable lesson text.")

    evidence_by_topic = _topic_evidence(source_text, clean_topics) if source_text else {}
    unmatched_topics = [
        topic for topic, evidence in evidence_by_topic.items() if not evidence
    ]
    if unmatched_topics:
        names = ", ".join(unmatched_topics)
        raise ValueError(
            f"These topics were not found in the lesson text: {names}. "
            "Check the names or upload lesson pages that cover them."
        )

    fill_questions = _fill_in_questions(source_text, clean_topics)
    short_questions = []
    # Pick a question kind for each of Q2-Q5. Rotate kinds so the four questions
    # are not all the same type — whether or not lesson evidence is available.
    short_kinds: list[str | None] = []
    for index in range(4):
        topic = clean_topics[index % len(clean_topics)]
        evidence = None
        if evidence_by_topic:
            ev_list = evidence_by_topic.get(topic, [])
            evidence = _evidence_excerpt(ev_list[index % len(ev_list)]) if ev_list else None
        short_kinds.append(_evidence_kind(evidence) if evidence else None)
    resolved = [k for k in short_kinds if k is not None]
    if resolved:
        if len(set(resolved)) == 1:
            base_kind = resolved[0]
            rotated = [base_kind]
            for k in QUESTION_KINDS:
                if k != base_kind and len(rotated) < 4:
                    rotated.append(k)
            short_kinds = rotated
    else:
        # No evidence at all: assign a different kind to each question.
        short_kinds = list(QUESTION_KINDS[:4])
    for index in range(4):
        topic = clean_topics[index % len(clean_topics)]
        related_topic = clean_topics[(index + 1) % len(clean_topics)]
        if related_topic.casefold() == topic.casefold():
            related_topic = "another approach"
        evidence = None
        if evidence_by_topic:
            ev_list = evidence_by_topic.get(topic, [])
            evidence = _evidence_excerpt(ev_list[index % len(ev_list)]) if ev_list else None
        short_questions.append(
            _short_question(
                topic, related_topic, evidence, index, difficulty, kind=short_kinds[index]
            )
        )

    long_options = _build_long_options(
        clean_topics,
        evidence_by_topic,
        difficulty,
        include_programming,
        programming_language,
    )
    return _format_midterm_paper(
        details["Subject"],
        details["Course / Class"],
        details["Duration"],
        difficulty,
        fill_questions,
        short_questions,
        long_options,
    )


def produce_paper(
    values: dict[str, str],
    raw_topics: str,
    pdf_paths: tuple[str, ...],
    include_programming: bool,
    use_ollama: bool,
) -> str:
    """Do all the slow work (PDF reading and paper generation) without touching Tk.

    Everything is passed in as plain values so this is safe to run in a worker thread.
    """
    source_text = extract_pdf_text(pdf_paths)
    topics = parse_topics(raw_topics)
    if not topics and source_text:
        topics = extract_topics(source_text)
    common_args = (
        values["subject"],
        values["course"],
        values["duration"],
        topics,
        source_text,
        values["difficulty"],
        include_programming,
        values["programming_language"],
    )
    if use_ollama:
        return generate_with_ollama(
            *common_args,
            values["ollama_url"],
            values["ollama_model"],
        )
    return build_midterm_paper(*common_args)


class QuestionPaperGenerator(tk.Frame):
    """Tkinter screen for entering lessons and generating a mid-term paper."""

    def __init__(self, master: tk.Misc) -> None:
        super().__init__(master, bg=COLORS["background"])
        self.columnconfigure(0, weight=1)
        self.rowconfigure(3, weight=1)
        self.pdf_paths: tuple[str, ...] = ()
        self.paper: str | None = None
        self._generating = False
        self._results: queue.Queue[tuple[str, str]] = queue.Queue()
        self._poll_job = None
        self.selected_topics: list[str] = []
        self._wide_layout: bool | None = None
        self._configure_styles()
        self._build_form()
        self._build_preview()
        self._reflow_form(self.winfo_width())

    def _configure_styles(self) -> None:
        style = ttk.Style(self)
        style.configure(
            "CMS.TCombobox",
            padding=(10, 6),
            fieldbackground="#FFFFFF",
            background=COLORS["button"],
            foreground=COLORS["text"],
            bordercolor=COLORS["border"],
            lightcolor=COLORS["border"],
            darkcolor=COLORS["border"],
            arrowsize=14,
            font=("Segoe UI", 9),
        )
        style.map(
            "CMS.TCombobox",
            fieldbackground=[
                ("readonly", "#FFFFFF"),
                ("disabled", "#E9EEF4"),
            ],
            foreground=[
                ("disabled", COLORS["muted"]),
                ("readonly", COLORS["text"]),
            ],
            bordercolor=[
                ("focus", COLORS["accent"]),
                ("readonly", COLORS["border"]),
            ],
        )

    def _on_resize(self, event) -> None:
        if event.widget is self:
            self.description_label.configure(wraplength=max(min(event.width - 230, 900), 280))
            self._reflow_form(event.width)

    def _reflow_form(self, width: int) -> None:
        if not hasattr(self, "preview_card"):
            return
        wide = width >= 1150
        if wide == self._wide_layout:
            return
        self._wide_layout = wide
        self.columnconfigure(
            0, weight=1, uniform="paper_layout" if wide else ""
        )
        self.columnconfigure(
            1, weight=1 if wide else 0, uniform="paper_layout" if wide else ""
        )
        self.rowconfigure(2, weight=1 if wide else 0)
        self.rowconfigure(3, weight=0 if wide else 1)

        if wide:
            self.form_panel.grid_configure(
                row=2, column=0, columnspan=1, sticky="nsew", padx=(0, 12)
            )
            self.preview_card.grid_configure(
                row=2, column=1, columnspan=1, rowspan=1, sticky="nsew", padx=(12, 0)
            )
        else:
            self.form_panel.grid_configure(
                row=2, column=0, columnspan=2, sticky="ew", padx=0
            )
            self.preview_card.grid_configure(
                row=3, column=0, columnspan=2, rowspan=1, sticky="nsew", padx=0
            )

    def _section_label(self, parent: tk.Misc, text: str) -> tk.Label:
        return tk.Label(
            parent,
            text=text,
            bg=COLORS["surface"],
            fg=COLORS["accent_hover"],
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        )

    def _card_frame(self, parent: tk.Misc) -> tk.Frame:
        return tk.Frame(
            parent,
            bg=COLORS["surface"],
            padx=18,
            pady=16,
            highlightthickness=1,
            highlightbackground=COLORS["border"],
            highlightcolor=COLORS["border"],
        )

    def _entry(self, parent: tk.Misc, variable: tk.Variable, **extra) -> tk.Entry:
        return tk.Entry(
            parent,
            textvariable=variable,
            bg="#FFFFFF",
            fg=COLORS["text"],
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=COLORS["border"],
            highlightcolor=COLORS["accent"],
            disabledbackground="#E9EEF4",
            disabledforeground=COLORS["muted"],
            insertbackground=COLORS["accent"],
            font=("Segoe UI", 10),
            **extra,
        )

    def _button(
        self,
        parent: tk.Misc,
        text: str,
        command,
        primary: bool = False,
        padx: int = 14,
        pady: int = 7,
        **extra,
    ) -> tk.Button:
        bg = COLORS["accent"] if primary else COLORS["button"]
        fg = "#FFFFFF" if primary else COLORS["accent_hover"]
        hover_bg = COLORS["accent_hover"] if primary else COLORS["button_hover"]
        button = tk.Button(
            parent,
            text=text,
            command=command,
            bg=bg,
            fg=fg,
            activebackground=hover_bg,
            activeforeground=fg,
            disabledforeground="#AAB6C4",
            relief="flat",
            bd=0,
            padx=padx,
            pady=pady,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
            **extra,
        )
        button.bind(
            "<Enter>",
            lambda _event: button.configure(bg=hover_bg)
            if button["state"] == "normal" else None,
        )
        button.bind(
            "<Leave>",
            lambda _event: button.configure(bg=bg)
            if button["state"] == "normal" else None,
        )
        return button

    def _build_form(self) -> None:
        self.columnconfigure(0, weight=1)
        self.columnconfigure(1, weight=1)
        self.rowconfigure(2, weight=1)
        hero = tk.Frame(self, bg="#17283E", padx=24, pady=20)
        hero.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 18))
        hero.columnconfigure(0, weight=1)
        tk.Label(
            hero,
            text="ASSESSMENT WORKSPACE",
            bg="#17283E",
            fg="#7DDED0",
            font=("Segoe UI", 8, "bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="w", pady=(0, 5))
        tk.Label(
            hero,
            text="Question paper studio",
            bg="#17283E",
            fg="#FFFFFF",
            font=("Segoe UI", 22, "bold"),
            anchor="w",
        ).grid(row=1, column=0, sticky="w")
        self.description_label = tk.Label(
            hero,
            text=(
                "Build a balanced 40-mark mid-term paper from your topics or lesson PDFs."
            ),
            bg="#17283E",
            fg="#C4D0DE",
            font=("Segoe UI", 9),
            anchor="w",
            justify="left",
        )
        self.description_label.grid(row=2, column=0, sticky="ew", pady=(5, 0))
        mark_badge = tk.Frame(hero, bg="#243A53", padx=17, pady=10)
        mark_badge.grid(row=0, column=1, rowspan=3, sticky="e", padx=(18, 0))
        tk.Label(
            mark_badge,
            text="40",
            bg="#243A53",
            fg="#7DDED0",
            font=("Segoe UI", 22, "bold"),
        ).pack()
        tk.Label(
            mark_badge,
            text="MARKS",
            bg="#243A53",
            fg="#E4EDF5",
            font=("Segoe UI", 8, "bold"),
        ).pack()

        self.bind("<Configure>", self._on_resize)
        self.form_panel = tk.Frame(self, bg=COLORS["background"])
        self.form_panel.grid(row=1, column=0, sticky="nsew")
        self.form_panel.columnconfigure(0, weight=1)

        self.variables = {
            "course": tk.StringVar(value=DCME_COURSE),
            "class": tk.StringVar(value=DCME_CLASS),
            "subject": tk.StringVar(value=""),
            "duration": tk.StringVar(value="90 minutes"),
            "difficulty": tk.StringVar(value="Medium"),
            "programming_language": tk.StringVar(value="Python"),
            "ollama_url": tk.StringVar(
                value=os.getenv("OLLAMA_URL")
                or os.getenv("OLLAMA_HOST")
                or "http://localhost:11434"
            ),
            "ollama_model": tk.StringVar(value=os.getenv("OLLAMA_MODEL") or "llama3.2"),
        }

        self.details_card = self._card_frame(self.form_panel)
        details_card = self.details_card
        details_card.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        details_card.columnconfigure(1, weight=1)
        details_card.columnconfigure(3, weight=1)

        self._section_label(details_card, "01  PAPER DETAILS").grid(
            row=0, column=0, columnspan=4, sticky="w", pady=(0, 10)
        )

        tk.Label(
            details_card,
            text="Course",
            bg=COLORS["surface"],
            fg=COLORS["secondary"],
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).grid(row=1, column=0, sticky="w", padx=(0, 8), pady=4)
        course_combo = ttk.Combobox(
            details_card,
            textvariable=self.variables["course"],
            values=(DCME_COURSE,),
            state="readonly",
            width=26,
            style="CMS.TCombobox",
        )
        course_combo.grid(row=1, column=1, sticky="ew", padx=(0, 14), pady=4, ipady=4)

        tk.Label(
            details_card,
            text="Class",
            bg=COLORS["surface"],
            fg=COLORS["secondary"],
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).grid(row=1, column=2, sticky="w", padx=(0, 8), pady=4)
        class_combo = ttk.Combobox(
            details_card,
            textvariable=self.variables["class"],
            values=(DCME_CLASS,),
            state="readonly",
            width=12,
            style="CMS.TCombobox",
        )
        class_combo.grid(row=1, column=3, sticky="ew", pady=4, ipady=4)

        tk.Label(
            details_card,
            text="Subject",
            bg=COLORS["surface"],
            fg=COLORS["secondary"],
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).grid(row=2, column=0, sticky="w", padx=(0, 8), pady=4)
        self.subject_combo = ttk.Combobox(
            details_card,
            textvariable=self.variables["subject"],
            values=tuple(DCME_SUBJECTS.keys()),
            state="readonly",
            width=26,
            style="CMS.TCombobox",
        )
        self.subject_combo.grid(row=2, column=1, sticky="ew", padx=(0, 14), pady=4, ipady=4)
        self.subject_combo.bind("<<ComboboxSelected>>", self._on_subject_selected)

        tk.Label(
            details_card,
            text="Duration",
            bg=COLORS["surface"],
            fg=COLORS["secondary"],
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).grid(row=2, column=2, sticky="w", padx=(0, 8), pady=4)
        self._entry(details_card, self.variables["duration"]).grid(
            row=2, column=3, sticky="ew", pady=4, ipady=4
        )

        tk.Label(
            details_card,
            text="Difficulty",
            bg=COLORS["surface"],
            fg=COLORS["secondary"],
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).grid(row=3, column=0, sticky="w", padx=(0, 8), pady=4)
        ttk.Combobox(
            details_card,
            textvariable=self.variables["difficulty"],
            values=DIFFICULTY_LEVELS,
            state="readonly",
            width=12,
            style="CMS.TCombobox",
        ).grid(row=3, column=1, sticky="ew", padx=(0, 14), pady=4)

        self.source_card = self._card_frame(self.form_panel)
        source_card = self.source_card
        source_card.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        source_card.columnconfigure(0, weight=1)

        self._section_label(source_card, "02  SOURCE MATERIAL").grid(
            row=0, column=0, sticky="w", pady=(0, 10)
        )

        tk.Label(
            source_card,
            text="Choose topics from the subject list",
            bg=COLORS["surface"],
            fg=COLORS["secondary"],
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).grid(row=1, column=0, sticky="w", pady=(0, 3))
        topic_row = tk.Frame(source_card, bg=COLORS["surface"])
        topic_row.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        topic_row.columnconfigure(0, weight=1)
        self.topics_combo = ttk.Combobox(
            topic_row,
            values=(),
            state="readonly",
            width=40,
            font=("Segoe UI", 9),
            style="CMS.TCombobox",
        )
        self.topics_combo.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        self.topics_combo.bind("<<ComboboxSelected>>", self._on_topic_selected)
        self._button(
            topic_row,
            text="Add topic  +",
            command=self._add_selected_topic,
        ).grid(row=0, column=1, sticky="w")

        tk.Label(
            source_card,
            text="Selected topics  ·  separate with commas",
            bg=COLORS["surface"],
            fg=COLORS["secondary"],
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).grid(row=3, column=0, sticky="w", pady=(0, 3))
        self.topics_input = tk.Text(
            source_card,
            height=3,
            wrap="word",
            bg="#FFFFFF",
            fg=COLORS["text"],
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=COLORS["border"],
            highlightcolor=COLORS["accent"],
            insertbackground=COLORS["accent"],
            font=("Segoe UI", 9),
        )
        self.topics_input.grid(row=4, column=0, sticky="ew")

        source_row = tk.Frame(source_card, bg=COLORS["surface"])
        source_row.grid(row=5, column=0, sticky="ew")
        source_row.columnconfigure(1, weight=1)
        self._button(
            source_row,
            text="Attach lesson PDFs",
            command=self.choose_pdfs,
        ).grid(row=0, column=0, sticky="w")
        self.pdf_status = tk.Label(
            source_row,
            text="No PDFs selected",
            bg=COLORS["surface"],
            fg=COLORS["secondary"],
            font=("Segoe UI", 8),
            anchor="w",
            wraplength=620,
            justify="left",
        )
        self.pdf_status.grid(row=0, column=1, sticky="w", padx=(10, 0))

        self.options_card = self._card_frame(self.form_panel)
        options_card = self.options_card
        options_card.grid(row=2, column=0, sticky="ew", pady=(0, 12))
        options_card.columnconfigure(2, weight=1)

        self._section_label(options_card, "03  GENERATION OPTIONS").grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 10)
        )

        self.include_programming = tk.BooleanVar(value=False)
        self.programming_chk = tk.Checkbutton(
            options_card,
            text="Include programming questions",
            variable=self.include_programming,
            command=self._toggle_programming_options,
            bg=COLORS["surface"],
            fg=COLORS["text"],
            activebackground=COLORS["surface"],
            activeforeground=COLORS["text"],
            selectcolor=COLORS["background"],
            font=("Segoe UI", 9),
            anchor="w",
        )
        self.programming_chk.grid(row=1, column=0, columnspan=2, sticky="w", pady=(0, 8))

        tk.Label(
            options_card,
            text="Language",
            bg=COLORS["surface"],
            fg=COLORS["secondary"],
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).grid(row=1, column=2, sticky="w", padx=(0, 8), pady=(0, 8))
        self.programming_language_entry = self._entry(
            options_card, self.variables["programming_language"], state="disabled"
        )
        self.programming_language_entry.grid(
            row=1, column=3, sticky="ew", pady=(0, 8), ipady=4
        )

        self.use_ollama = tk.BooleanVar(value=False)
        self.ollama_chk = tk.Checkbutton(
            options_card,
            text="Use local Ollama AI",
            variable=self.use_ollama,
            command=self._toggle_ollama_options,
            bg=COLORS["surface"],
            fg=COLORS["text"],
            activebackground=COLORS["surface"],
            activeforeground=COLORS["text"],
            selectcolor=COLORS["background"],
            font=("Segoe UI", 9),
            anchor="w",
        )
        self.ollama_chk.grid(row=2, column=0, columnspan=2, sticky="w", pady=(0, 8))

        tk.Label(
            options_card,
            text="Ollama URL",
            bg=COLORS["surface"],
            fg=COLORS["secondary"],
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).grid(row=2, column=2, sticky="w", padx=(0, 8), pady=(0, 8))
        self.ollama_url_entry = self._entry(
            options_card, self.variables["ollama_url"], state="disabled"
        )
        self.ollama_url_entry.grid(
            row=2, column=3, sticky="ew", pady=(0, 8), ipady=4
        )

        tk.Label(
            options_card,
            text="Model",
            bg=COLORS["surface"],
            fg=COLORS["secondary"],
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).grid(row=3, column=0, sticky="w", pady=(0, 0))
        self.ollama_model_entry = self._entry(
            options_card, self.variables["ollama_model"], state="disabled"
        )
        self.ollama_model_entry.grid(
            row=3, column=1, sticky="ew", padx=(0, 12), pady=(0, 0), ipady=4
        )

        self.actions = tk.Frame(self.form_panel, bg=COLORS["background"], pady=3)
        actions = self.actions
        actions.grid(row=3, column=0, sticky="ew", pady=(0, 8))
        self.generate_button = self._button(
            actions,
            text="Generate paper  →",
            command=self.generate,
            primary=True,
            padx=20,
            pady=10,
        )
        self.generate_button.pack(side="left")
        self.export_button = self._button(
            actions,
            text="Export .txt",
            command=self.export,
            padx=16,
            pady=10,
            state="disabled",
        )
        self.export_button.pack(side="left", padx=(8, 0))
        tk.Label(
            actions,
            text="40 marks  ·  90 minutes",
            bg=COLORS["background"],
            fg=COLORS["muted"],
            font=("Segoe UI", 9, "bold"),
        ).pack(side="right", pady=8)

    def _toggle_programming_options(self) -> None:
        self.programming_language_entry.configure(
            state="normal" if self.include_programming.get() else "disabled"
        )

    def _toggle_ollama_options(self) -> None:
        state = "normal" if self.use_ollama.get() else "disabled"
        self.ollama_url_entry.configure(state=state)
        self.ollama_model_entry.configure(state=state)

    def _on_subject_selected(self, _event=None) -> None:
        subject = self.variables["subject"].get()
        topics = DCME_SUBJECTS.get(subject, ())
        self.topics_combo.configure(values=topics)
        self.topics_combo.set("")

    def _on_topic_selected(self, _event=None) -> None:
        pass  # topic is added via the + Add button

    def _add_selected_topic(self) -> None:
        if not hasattr(self, "selected_topics"):
            self.selected_topics: list[str] = []
        topic = self.topics_combo.get().strip()
        if not topic:
            return
        if topic in self.selected_topics:
            return
        self.selected_topics.append(topic)
        self._refresh_topics_text()
        self.topics_combo.set("")

    def _refresh_topics_text(self) -> None:
        self.topics_input.delete("1.0", "end")
        self.topics_input.insert("1.0", ", ".join(getattr(self, "selected_topics", [])))


    def _build_preview(self) -> None:
        self.preview_card = self._card_frame(self)
        preview_card = self.preview_card
        preview_card.grid(row=2, column=1, sticky="nsew", pady=(0, 10))
        preview_card.columnconfigure(0, weight=1)
        preview_card.rowconfigure(2, weight=1)
        preview_header = tk.Frame(preview_card, bg=COLORS["surface"])
        preview_header.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        preview_header.columnconfigure(0, weight=1)
        tk.Label(
            preview_header,
            text="PAPER PREVIEW",
            bg=COLORS["surface"],
            fg=COLORS["accent_hover"],
            font=("Segoe UI", 8, "bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="w")
        tk.Label(
            preview_header,
            text="A print-ready view of your generated exam",
            bg=COLORS["surface"],
            fg=COLORS["secondary"],
            font=("Segoe UI", 9),
            anchor="w",
        ).grid(row=1, column=0, sticky="w", pady=(3, 0))
        self.preview_status = tk.Label(
            preview_header,
            text="WAITING",
            bg=COLORS["tint"],
            fg=COLORS["accent_hover"],
            font=("Segoe UI", 8, "bold"),
            padx=10,
            pady=5,
        )
        self.preview_status.grid(row=0, column=1, rowspan=2, sticky="e", padx=(8, 0))

        tk.Frame(preview_card, bg=COLORS["border"], height=1).grid(
            row=1, column=0, sticky="ew", pady=(0, 12)
        )
        paper_surface = tk.Frame(
            preview_card,
            bg="#F0F3F8",
            padx=12,
            pady=12,
        )
        paper_surface.grid(row=2, column=0, sticky="nsew")
        paper_surface.columnconfigure(0, weight=1)
        paper_surface.rowconfigure(0, weight=1)
        self.preview = tk.Text(
            paper_surface,
            width=1,
            height=20,
            wrap="word",
            bg="#FFFFFF",
            fg=COLORS["text"],
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground="#E1E7EF",
            highlightcolor=COLORS["accent"],
            insertbackground=COLORS["accent"],
            padx=22,
            pady=22,
            spacing1=1,
            spacing3=3,
            font=("Georgia", 10),
            state="disabled",
        )
        self.preview.grid(row=0, column=0, sticky="nsew")
        self.preview_scrollbar = ttk.Scrollbar(
            paper_surface,
            orient="vertical",
            command=self.preview.yview,
            style="CMS.Vertical.TScrollbar",
        )
        self.preview.configure(yscrollcommand=self.preview_scrollbar.set)
        self.preview_scrollbar.grid(row=0, column=1, sticky="ns")
        self.preview.tag_configure(
            "title",
            justify="center",
            font=("Georgia", 15, "bold"),
            foreground=COLORS["text"],
            spacing1=10,
            spacing3=8,
        )
        self.preview.tag_configure(
            "section",
            font=("Segoe UI", 10, "bold"),
            foreground=COLORS["accent_hover"],
            spacing1=12,
            spacing3=5,
        )
        self.preview.tag_configure(
            "subheading",
            font=("Georgia", 10, "bold"),
            spacing1=6,
        )
        self.preview.tag_configure(
            "divider",
            justify="center",
            foreground=COLORS["muted"],
        )
        self._set_preview(
            "Your question paper will appear here.\n\n"
            "Choose a subject, add lesson topics or PDFs, then generate your "
            "paper to review the formatted exam."
        )

    def choose_pdfs(self) -> None:
        paths = filedialog.askopenfilenames(
            parent=self,
            title="Choose lesson PDFs",
            filetypes=(("PDF files", "*.pdf"),),
        )
        if paths:
            self.pdf_paths = tuple(paths)
            names = ", ".join(Path(path).name for path in self.pdf_paths)
            self.pdf_status.configure(text=f"{len(self.pdf_paths)} PDF(s): {names}")

    def generate(self) -> None:
        """Start generating in a worker thread so the window never freezes."""
        if self._generating:
            return

        # Read every widget value here on the UI thread; the worker only gets plain data.
        values = {key: variable.get() for key, variable in self.variables.items()}
        raw_topics = self.topics_input.get("1.0", "end-1c")
        pdf_paths = self.pdf_paths
        include_programming = self.include_programming.get()
        use_ollama = self.use_ollama.get()

        self._set_generating(True)
        if use_ollama:
            self._set_preview(
                "Generating with Ollama... this can take a minute or two on a "
                "modest laptop. You can keep using the window."
            )
        else:
            self._set_preview("Generating paper...")

        results = self._results

        def worker() -> None:
            try:
                paper = produce_paper(
                    values, raw_topics, pdf_paths, include_programming, use_ollama
                )
            except (OSError, RuntimeError, ValueError) as exc:
                results.put(("error", str(exc)))
            except Exception as exc:  # keep the UI from waiting forever on a bug
                results.put(("error", f"Unexpected error: {exc}"))
            else:
                results.put(("ok", paper))

        threading.Thread(target=worker, daemon=True).start()
        self._poll_job = self.after(100, self._poll_result)

    def _set_generating(self, generating: bool) -> None:
        self._generating = generating
        self.generate_button.configure(
            state="disabled" if generating else "normal",
            text="Generating..." if generating else "Generate paper  →",
        )

    def _poll_result(self) -> None:
        self._poll_job = None
        if not self.winfo_exists():
            return
        try:
            status, payload = self._results.get_nowait()
        except queue.Empty:
            self._poll_job = self.after(100, self._poll_result)
            return

        self._set_generating(False)
        if status == "error":
            if self.paper:
                self._set_preview(self.paper)
            else:
                self._set_preview(
                    "Enter topics or select one or more lesson PDFs, then click "
                    "'Generate Mid Paper' to preview the exam."
                )
            messagebox.showerror("Could not generate paper", payload, parent=self)
            return

        self.paper = payload
        self._set_preview(payload)
        self.export_button.configure(state="normal")

    def destroy(self) -> None:
        if self._poll_job is not None:
            try:
                self.after_cancel(self._poll_job)
            except tk.TclError:
                pass
            self._poll_job = None
        super().destroy()

    def _set_preview(self, paper: str) -> None:
        if "MID-TERM EXAMINATION" in paper:
            self.preview_status.configure(
                text="READY",
                bg="#DDF4E6",
                fg="#166534",
            )
        elif paper.startswith("Generating"):
            self.preview_status.configure(
                text="GENERATING",
                bg="#FFF2D8",
                fg="#92400E",
            )
        else:
            self.preview_status.configure(
                text="WAITING",
                bg=COLORS["tint"],
                fg=COLORS["accent_hover"],
            )
        self.preview.configure(state="normal")
        self.preview.delete("1.0", "end")
        for line in paper.splitlines():
            if line == "MID-TERM EXAMINATION" or line == "END OF QUESTION PAPER":
                tag = "title"
            elif line.startswith("SECTION "):
                tag = "section"
            elif line.startswith("="):
                tag = "divider"
            elif line.startswith(("INSTRUCTIONS", "1. Fill in", "Answer questions", "Answer either")):
                tag = "subheading"
            else:
                tag = None
            if tag:
                self.preview.insert("end", line + "\n", tag)
            else:
                self.preview.insert("end", line + "\n")
        self.preview.configure(state="disabled")

    def export(self) -> None:
        if not self.paper:
            messagebox.showerror(
                "No paper to export", "Generate a question paper first.", parent=self
            )
            return
        path = filedialog.asksaveasfilename(
            parent=self,
            title="Export mid-term paper",
            defaultextension=".txt",
            filetypes=(("Text files", "*.txt"),),
            initialfile="mid-term-question-paper.txt",
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as output_file:
                output_file.write(self.paper)
        except OSError as exc:
            messagebox.showerror(
                "Export failed", f"Could not save the paper:\n{exc}", parent=self
            )
            return
        messagebox.showinfo("Export complete", "Mid-term paper exported.", parent=self)
