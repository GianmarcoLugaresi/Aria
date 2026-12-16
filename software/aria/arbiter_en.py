"""La «regia» delle risposte, in inglese: le stesse tabelle di arbiter.py (reazioni, parole del parlato, riempitivi, argomenti, pareri)."""
from __future__ import annotations

import re

REACTIONS = {
    "sorpresa": ["Really?", "No way!", "Oh, really?", "Seriously?"],
    "positiva": ["Oh, nice!", "How lovely!", "Nice!"],
    "negativa": ["Oh no.", "Oh, what a shame.", "Ugh, bad luck."],
    "accordo": ["Oh yes.", "Yeah, right.", "Tell me about it."],
}
POLARITY = [
    ("negativa", re.compile(r"\b(?:i lost|lost my|broke|broken|doesn t work|didn t work|stopped working|missed (?:the|my)|late|traffic|a fine|cancel+ed|failed|flat tyre|flat tire|"
                            r"rain(?:ed|ing|s)?|it s raining|ugh|damn|unfortunately|bad luck|what a shame|fell|crashed|stuck)\b")),
    ("sorpresa", re.compile(r"\b(?:guess what|you know what|you won t believe|i found out|i discovered|incredible|unbelievable|crazy|never seen|for the first time|finally)\b")),
    ("positiva", re.compile(r"\b(?:nice|lovely|great|beautiful|delicious|amazing|i loved|i liked|i enjoyed|had fun|so much fun|i bought|i got a|present|gift|holiday|vacation|party|"
                            r"dinner with|pizza|ice cream|sunny)\b")),
    ("accordo", re.compile(r"\b(?:so (?:hot|cold)|it s (?:hot|cold|freezing|boiling)|mondays?|always the same|every time|every year|as always)\b")),
]

MARKERS = {
    "parere": ["Honestly,", "Well,", "Look,"],
    "posizione": ["Well,", "Look,", "I mean,"],
    "spiega": ["So,", "Okay, so", "Basically,"],
    "traino": ["Well,", "Hmm,"],
    "attrito": ["Come on,", "Oh, come on,", "Nah,"],
    "chiacchiera": ["Well,", "Oh,"],
    None: ["So,", "Well,", "Look,"],
}
MARKER_DOSE = 0.4
EXTRA_MARKERS = ("so", "well", "anyway", "right", "okay", "look")
ASKS_BACK = re.compile(r"\b(?:and you|what about you|how about you|and yourself|you too)\s*$")
OPENED =re.compile(r"^(?:ah|oh|eh|well|so|okay|ok|look|hmm|hm+|um|uh|yes|yeah|no|nah|sure|right|honestly|basically|actually|anyway|come on|wow|hey|hi|hello|thanks|sorry|really|i mean)\b")
SAFE_START = {"the", "a", "an", "it", "it s", "its", "that", "that s", "this", "there", "there s", "they", "we", "you", "he", "she", "my", "your", "our", "if", "when", "what", "how",
              "why", "some", "most", "many", "not", "maybe", "probably", "just", "think", "imagine", "picture", "try", "depends", "sometimes", "usually", "people", "everyone",
              "nothing", "everything", "today", "tomorrow", "yesterday", "now", "here", "for", "with", "in", "on", "at", "to", "and", "but", "or", "because", "since", "go",
              "do", "don t", "is", "are", "was", "were", "be", "being", "having", "who", "where", "all", "every", "each", "one", "two", "both", "either", "neither", "more",
              "less", "much", "very", "too", "also", "still", "already", "never", "always", "good", "bad", "better", "best", "worse", "worst"}
KEEP_CASE = {"i"}                                  # «I think…» resta «Well, I think…»

FILLER_KINDS = {
    "domanda": ["Hmm, let's see.", "Well…", "Let me think."],
    "parere": ["Hmm, let me think.", "Well… let's see.", "Ooh, good one."],
    "racconto": ["Oh…", "Hmm…"],
    "spiega": ["So…", "Okay, so…", "Well, let's see."],
}

ASKS = re.compile(r"^(?:(?:ok|okay|and|but|so|well|hey|hi|aria)\s+)*(?:how|what|who|where|when|why|which|whose|do you|did you|are you|have you|can you|could you|would you|will you|is it|is there|"
                  r"are there|tell me|guess)\b|\b(?:how are you|how s it going|how is it going|what s up|what are you doing|how do you feel|what do you think)\b")
REQUEST = re.compile(r"^(?:(?:ok|okay|and|but|so|well|hey|aria|please|now)\s+)*(?:tell|give|show|play|put|open|close|turn|set|start|stop|find|search|look|read|write|send|call|remind|add|"
                     r"remove|delete|cancel|repeat|continue|go|let s|help|make|sing|explain)\b")

TOPIC_ASK = re.compile(r"\b(?:i don t know what to (?:talk about|say)|i have nothing to say|what (?:should|shall|could) we talk about|what do we talk about|you pick|you choose|you decide|"
                       r"up to you|i m bored|i am bored|let s chat|let s talk)\b")
TOPIC_TELL = re.compile(r"\b(?:tell me something|you talk|talk to me|keep me company|say something|entertain me)\b(?! about)")
GENERIC_TOPICS = ["something good they ate recently", "a film or a series they liked", "a place they would like to go to", "what they would do with a completely free day",
                  "a song that puts them in a good mood", "the dish they cook best", "a nice summer memory"]
TOPIC_QUESTIONS = {                                  # (CONV-07: se il chatbot non propone l'argomento, la domanda la fa Aria — vedi arbiter.topic_question)
    "something good they ate recently": "What's the best thing you've eaten lately?",
    "a film or a series they liked": "Is there a film or a series you've enjoyed recently?",
    "a place they would like to go to": "Is there a place you'd love to go to?",
    "what they would do with a completely free day": "What would you do with a completely free day?",
    "a song that puts them in a good mood": "Is there a song that always puts you in a good mood?",
    "the dish they cook best": "What's the dish you cook best?",
    "a nice summer memory": "Do you have a nice memory from this summer?",
}
TOPIC_WORDS = {
    "something good they ate recently": r"\b(?:ate|eat\w*|food|dish\w*|meal\w*|tast\w*)\b",
    "a film or a series they liked": r"\b(?:films?|movies?|series|shows?|cinema)\b",
    "a place they would like to go to": r"\b(?:places?|travel\w*|trips?|visit\w*)\b",
    "what they would do with a completely free day": r"\b(?:free day|day off|free time)\b",
    "a song that puts them in a good mood": r"\b(?:songs?|music|tunes?)\b",
    "the dish they cook best": r"\b(?:dish\w*|cook\w*|recipes?)\b",
    "a nice summer memory": r"\b(?:summer|memor\w*|holiday\w*|vacation\w*)\b",
}
PROPOSAL = re.compile(r"\b(?:if you (?:like|want|fancy)|how about|what about|we could|shall we|let s talk|lets talk|tell me (?:about|a|an|what|which)|"
                      r"do you have|have you (?:ever|got)|would you like to talk)\b")

OPTIONS = [re.compile(r"\b(?:is it )?better(?: to)?\s+(?P<a>[\w' ]{1,40}?)\s+or\s+(?P<b>[\w' ]{1,40}?)\s*(?:[?,.!]|$)", re.I),
           re.compile(r"\b(?:would you rather|do you prefer|which do you prefer|what do you prefer)\s+(?P<a>[\w' ]{1,40}?)\s+or\s+(?P<b>[\w' ]{1,40}?)\s*(?:[?,.!]|$)", re.I)]
PICK_BEFORE = re.compile(r"\b(?:i d (?:go with|go for|pick|choose|say)|i would (?:go with|go for|pick|choose|say)|i (?:pick|choose|prefer)|definitely|go for|vote for|team|"
                         r"for me)\s+(?:\w+\s+){0,3}$")
PICK_AFTER = re.compile(r"^(?:\w+\s+){0,3}?(?:all the way|hands down|no doubt|without a doubt|for sure|definitely|wins|is better|is way better|every time|for me)\b")
NEGATED = re.compile(r"\b(?:not|never|rather than|instead of|over)\b")
CLAUSE = re.compile(r"[.;:!?…]|\b(?:but|while|whereas|than|though|although)\b")
OWN_OPINION = re.compile(r"^(?:(?:well|so|but|and|honestly|look)\s+)*(?:i think|i reckon|i feel like|in my opinion|for me|personally|to me|i find)\b|\b(?:is overrated|is underrated|is the best|"
                         r"is the worst|is boring|is better than|is worse than|i don t like|i hate|i love)\b")
TASTE = re.compile(r"\b(?:best|worst|better|worse|overrated|underrated|boring|fun|beautiful|ugly|good|bad|like|love|hate|prefer|nicer|tastier|cooler)\b")
HEALTH = re.compile(r"\b(?:doctor|medicine|medication|pills?|therapy|diet|disease|illness|sick|pain|vaccin\w*|cancer|surgery|symptoms?|pregnan\w*)\b")

TEXT = {
    "q_no":"NO questions in this answer: no question mark. Close with a statement or a thought of your own.",
    "reacted": "You have ALREADY reacted out loud with \"{r}\": don't repeat it and don't add another exclamation, go straight on with what you want to say.",
    "kept": "Last time, between \"{a}\" and \"{b}\", you chose \"{p}\": stay consistent (change your mind only if they give you a new reason).",
    "disagree": "They gave their own opinion. If you see it differently, say so kindly with ONE reason (\"hmm, yes, but…\"); if you agree, say so and add a reason of your own. Don't just agree to please them.",
    "direct": "Be clear-cut: no half measures.",
    "soft": "Say it gently, leaving room for their view.",
    "propose_open": "They don't know what to talk about: you bring up the topic. A few days ago they told you: \"{t}\". Ask how it went, in one natural sentence.",
    "propose_like": "They don't know what to talk about: you propose ONE topic, starting from something they like (from your memories: \"{t}\"). One natural sentence and at most one short question.",
    "propose_any": "They don't know what to talk about: you propose ONE light topic by asking them about it, this one: {t}. You know nothing about them on this: "
                   "don't say things they supposedly did, ate or watched, you don't know them, ask. One natural sentence, like a friend (\"Hey, …\"), with one short question.",
    "tell_open": "They want you to do the talking: pick the topic yourself, something they told you a few days ago (\"{t}\"), and start from there.",
    "tell_like": "They want you to do the talking: pick the topic yourself, starting from something they like (from your memories: \"{t}\").",
    "tell_any": "They want you to do the talking: pick the topic yourself, this one: {t}. Share a thought or an opinion of yours, without making up things that "
                "happened to you or to them, then let them talk.",
    "accepted": "They said yes to the topic you proposed ({t}): get into it with something concrete, an opinion of yours or a precise question about it. "
                "Don't propose other topics.",
}
ACCEPTS = re.compile(r"^(?:(?:ok|okay|sure|yes|yeah|yep|fine|alright|all right|why not|sounds good|good idea|go on|go ahead|let s do it|let s talk about it|deal|cool|"
                     r"great|perfect)\s*)+$")
