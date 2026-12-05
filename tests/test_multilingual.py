import sqlite3
from io import BytesIO
from pathlib import Path

from fastapi.testclient import TestClient
from pypdf import PdfWriter

from backend import ai, database, main, materials, multilingual

app = main.app

ALL_8_LANGUAGES = [
    ("English", "en-IN", "ltr", "What is the SI unit of force?"),
    ("Kannada", "kn-IN", "ltr", "ಬಲದ SI ಘಟಕ ಯಾವುದು?"),
    ("Hindi", "hi-IN", "ltr", "बल की SI इकाई क्या है?"),
    ("Tamil", "ta-IN", "ltr", "விசையின் SI அலகு என்ன?"),
    ("Telugu", "te-IN", "ltr", "బలం యొక్క SI యూనిట్ ఏమిటి?"),
    ("Malayalam", "ml-IN", "ltr", "ബലത്തിന്റെ SI യൂണിറ്റ് എന്താണ്?"),
    ("Marathi", "mr-IN", "ltr", "बलाचे SI एकक काय आहे?"),
    ("Urdu", "ur-IN", "rtl", "قوت کی SI اکائی کیا ہے؟"),
]

LOCALIZED_FIXTURES = {
    "Kannada": {
        "title": "ಬಲ ಮತ್ತು ಚಲನೆ ರಸಪ್ರಶ್ನೆ",
        "topic": "ನ್ಯೂಟನ್‌ನ ನಿಯಮಗಳು",
        "q_text": "ನ್ಯೂಟನ್‌ನ ಎರಡನೇ ನಿಯಮದ ಪ್ರಕಾರ ಬಲ (Force) ಎಂದರೇನು?",
        "options": ["ದ್ರವ್ಯರಾಶಿ × ವೇಗೋತ್ಕರ್ಷ (m × a)", "ದ್ರವ್ಯರಾಶಿ + ವೇಗ", "ವೇಗ ÷ ಸಮಯ", "ದೂರ × ಸಮಯ"],
        "concept": "ಬಲ (Force)",
        "feedback": "ಸರಿಯಾದ ಉತ್ತರ! F = m × a ಎಂಬುದು ನ್ಯೂಟನ್‌ನ ಎರಡನೇ ನಿಯಮವಾಗಿದೆ.",
        "wrong_feedback": "ತಪ್ಪಾಗಿದೆ. F = m × a ಎಂಬುದನ್ನು ನೆನಪಿಡಿ; ಬಲವು ದ್ರವ್ಯರಾಶಿ ಮತ್ತು ವೇಗೋತ್ಕರ್ಷದ ಗುಣಲಬ್ಧವಾಗಿದೆ.",
        "simple_explanation": "ಒಂದು ವಸ್ತುವಿನ ಮೇಲಿನ ಬಲವು ಅದರ ದ್ರವ್ಯರಾಶಿ (m) ಮತ್ತು ವೇಗೋತ್ಕರ್ಷ (a) ಗುಣಲಬ್ಧಕ್ಕೆ ಸಮನಾಗಿರುತ್ತದೆ.",
        "remediation_expl": "ಬಲವು ವಸ್ತುವಿನ ವೇಗವನ್ನು ಬದಲಾಯಿಸುವ ಪ್ರಭಾವವಾಗಿದೆ. F = m × a.",
        "gap": "ಬಲ ಮತ್ತು ವೇಗದ ನಡುವಿನ ವ್ಯತ್ಯಾಸವನ್ನು ಸ್ಪಷ್ಟಪಡಿಸಿಕೊಳ್ಳಬೇಕು.",
        "revision": ["F = m × a (Newton's second law)", "SI ಘಟಕ: ನ್ಯೂಟನ್ (N)"],
        "hint": "F = m × ? ಸೂತ್ರವನ್ನು ನೆನಪಿಸಿಕೊಳ್ಳಿ.",
        "reassess_inst": "ಅಭ್ಯಾಸದ ನಂತರ ಕೆಳಗಿನ ಮರು-ಮೌಲ್ಯಮಾಪನ ಪ್ರಶ್ನೆಗಳಿಗೆ ಉತ್ತರಿಸಿ.",
        "tutor_answer": "ನ್ಯೂಟನ್‌ನ ಎರಡನೇ ನಿಯಮವು F = m × a ಎಂದು ಹೇಳುತ್ತದೆ. ಉದಾಹರಣೆಗೆ, 2 kg ವಸ್ತುವಿಗೆ 3 m/s² ವೇಗೋತ್ಕರ್ಷ ನೀಡಿದರೆ ಬಲ 6 N ಆಗುತ್ತದೆ.",
        "tutor_followup": "ದ್ರವ್ಯರಾಶಿ ದ್ವಿಗುಣವಾದರೆ ಬಲಕ್ಕೆ ಏನಾಗುತ್ತದೆ?",
    },
    "Hindi": {
        "title": "बल और गति प्रश्नोत्तरी",
        "topic": "न्यूटन के नियम",
        "q_text": "न्यूटन के दूसरे नियम के अनुसार बल (Force) क्या है?",
        "options": ["द्रव्यमान × त्वरण (m × a)", "द्रव्यमान + वेग", "वेग ÷ समय", "दूरी × समय"],
        "concept": "बल (Force)",
        "feedback": "सही उत्तर! F = m × a न्यूटन का दूसरा नियम है।",
        "wrong_feedback": "गलत। बल द्रव्यमान और त्वरण का गुणनफल (F = m × a) होता है।",
        "simple_explanation": "किसी वस्तु पर लगने वाला बल उसके द्रव्यमान (m) और त्वरण (a) के गुणनफल के बराबर होता है।",
        "remediation_expl": "बल वह कारण है जो किसी वस्तु की गति की अवस्था बदलता है। F = m × a।",
        "gap": "बल और वेग के बीच के अंतर को समझना आवश्यक है।",
        "revision": ["F = m × a (Newton's second law)", "SI मात्रक: न्यूटन (N)"],
        "hint": "सूत्र F = m × ? को याद करें।",
        "reassess_inst": "अभ्यास पूरा करने के बाद नीचे दिए गए पुनर्मूल्यांकन प्रश्नों के उत्तर दें।",
        "tutor_answer": "न्यूटन का दूसरा नियम F = m × a बताता है। उदाहरण के लिए, 2 kg वस्तु में 3 m/s² त्वरण के लिए 6 N बल चाहिए।",
        "tutor_followup": "यदि द्रव्यमान दोगुना हो जाए तो बल पर क्या प्रभाव पड़ेगा?",
    },
    "Tamil": {
        "title": "விசை மற்றும் இயக்கம் வினாடி வினா",
        "topic": "நியூட்டனின் விதிகள்",
        "q_text": "நியூட்டனின் இரண்டாம் விதியின்படி விசை (Force) என்பது என்ன?",
        "options": ["நிறை × முடுக்கம் (m × a)", "நிறை + திசைவேகம்", "திசைவேகம் ÷ நேரம்", "தூரம் × நேரம்"],
        "concept": "விசை (Force)",
        "feedback": "சரியான பதில்! F = m × a என்பது நியூட்டனின் இரண்டாம் விதியாகும்.",
        "wrong_feedback": "தவறு. விசை என்பது நிறை மற்றும் முடுக்கத்தின் பெருக்கற்பலன் (F = m × a) ஆகும்.",
        "simple_explanation": "ஒரு பொருளின் மீது செயல்படும் விசை அதன் நிறை (m) மற்றும் முடுக்கம் (a) ஆகியவற்றின் பெருக்கலுக்குச் சமம்.",
        "remediation_expl": "விசை என்பது ஒரு பொருளின் இயக்க நிலையை மாற்றும் செயல் ஆகும். F = m × a.",
        "gap": "விசை மற்றும் திசைவேகத்திற்கு இடையேயான வேறுபாட்டைத் தெளிவுபடுத்த வேண்டும்.",
        "revision": ["F = m × a (Newton's second law)", "SI அலகு: நியூட்டன் (N)"],
        "hint": "F = m × ? என்ற சூத்திரத்தை நினைவுகூருங்கள்.",
        "reassess_inst": "பயிற்சியை முடித்த பிறகு கீழே உள்ள மறுமதிப்பீட்டு வினாக்களுக்கு பதிலளிக்கவும்.",
        "tutor_answer": "நியூட்டனின் இரண்டாம் விதி F = m × a எனக் கூறுகிறது. எடுத்துக்காட்டாக 2 kg பொருளுக்கு 3 m/s² முடுக்கம் கொடுக்க 6 N விசை தேவை.",
        "tutor_followup": "நிறை இரட்டிப்பானால் விசை எவ்வாறு மாறும்?",
    },
    "Telugu": {
        "title": "బలం మరియు చలనం క్విజ్",
        "topic": "న్యూటన్ నియమాలు",
        "q_text": "న్యూటన్ రెండవ నియమం ప్రకారం బలం (Force) అంటే ఏమిటి?",
        "options": ["ద్రవ్యరాశి × త్వరణం (m × a)", "ద్రవ్యరాశి + వేగం", "వేగం ÷ సమయం", "దూరం × సమయం"],
        "concept": "బలం (Force)",
        "feedback": "సరైన సమాధానం! F = m × a అనేది న్యూటన్ రెండవ నియమం.",
        "wrong_feedback": "తప్పు. బలం ద్రవ్యరాశి మరియు త్వరణం యొక్క లబ్ధం (F = m × a).",
        "simple_explanation": "వస్తువుపై పనిచేసే బలం దాని ద్రవ్యరాశి (m) మరియు త్వరణం (a) లబ్ధానికి సమానం.",
        "remediation_expl": "బలం వస్తువు చలనాన్ని మార్చే ప్రభావం. F = m × a.",
        "gap": "బలం మరియు వేగం మధ్య తేడాను స్పష్టంగా అర్థం చేసుకోవాలి.",
        "revision": ["F = m × a (Newton's second law)", "SI యూనిట్: న్యూటన్ (N)"],
        "hint": "F = m × ? సూత్రాన్ని గుర్తుచేసుకోండి.",
        "reassess_inst": "అభ్యాసం తర్వాత క్రింది పునఃమూల్యాంకన ప్రశ్నలకు సమాధానం ఇవ్వండి.",
        "tutor_answer": "న్యూటన్ రెండవ నియమం F = m × a అని చెబుతుంది. ఉదాహరణకు 2 kg వస్తువుకు 3 m/s² త్వరణానికి 6 N బలం అవసరం.",
        "tutor_followup": "ద్రవ్యరాశి రెట్టింపైతే బలం ఎలా మారుతుంది?",
    },
    "Malayalam": {
        "title": "ബലവും ചലനവും ക്വിസ്",
        "topic": "ന്യൂട്ടന്റെ നിയമങ്ങൾ",
        "q_text": "ന്യൂട്ടന്റെ രണ്ടാം നിയമപ്രകാരം ബലം (Force) എന്നാൽ എന്ത്?",
        "options": ["പിണ്ഡം × ത്വരണം (m × a)", "പിണ്ഡം + പ്രവേഗം", "പ്രവേഗം ÷ സമയം", "ദൂരം × സമയം"],
        "concept": "ബലം (Force)",
        "feedback": "ശരിയായ ഉത്തരം! F = m × a എന്നതാണ് ന്യൂട്ടന്റെ രണ്ടാം നിയമം.",
        "wrong_feedback": "തെറ്റാണ്. ബലം എന്നാൽ പിണ്ഡവും ത്വരണവും ഗുണിച്ചതാണ് (F = m × a).",
        "simple_explanation": "ഒരു വസ്തുവിലെ ബലം അതിന്റെ പിണ്ഡത്തിന്റെയും (m) ത്വരണത്തിന്റെയും (a) ഗുണനഫലത്തിന് തുല്യമാണ്.",
        "remediation_expl": "ബലം ഒരു വസ്തുവിന്റെ ചലനാവസ്ഥ മാറ്റുന്നു. F = m × a.",
        "gap": "ബലവും പ്രവേഗവും തമ്മിലുള്ള വ്യത്യാസം വ്യക്തമാക്കേണ്ടതുണ്ട്.",
        "revision": ["F = m × a (Newton's second law)", "SI യൂണിറ്റ്: ന്യൂട്ടൺ (N)"],
        "hint": "F = m × ? എന്ന സൂത്രവാക്യം ഓർക്കുക.",
        "reassess_inst": "പരിശീലനത്തിന് ശേഷം താഴെയുള്ള പുനഃപരിശോധന ചോദ്യങ്ങൾക്ക് ഉത്തരം നൽകുക.",
        "tutor_answer": "ന്യൂട്ടന്റെ രണ്ടാം നിയമം F = m × a ആകുന്നു. ഉദാഹരണത്തിന് 2 kg വസ്തുവിന് 3 m/s² ത്വരണം നൽകാൻ 6 N ബലം വേണം.",
        "tutor_followup": "പിണ്ഡം ഇരട്ടിയായാൽ ബലത്തിന് എന്ത് സംഭവിക്കും?",
    },
    "Marathi": {
        "title": "बल आणि गती प्रश्नमंजुषा",
        "topic": "न्यूटनचे नियम",
        "q_text": "न्यूटनच्या दुसऱ्या नियमानुसार बल (Force) म्हणजे काय?",
        "options": ["वस्तुमान × त्वरण (m × a)", "वस्तुमान + वेग", "वेग ÷ वेळ", "अंतर × वेळ"],
        "concept": "बल (Force)",
        "feedback": "बरोबर उत्तर! F = m × a हा न्यूटनचा दुसरा नियम आहे.",
        "wrong_feedback": "चूक. बल म्हणजे वस्तुमान आणि त्वरण यांचा गुणाकार (F = m × a) होय.",
        "simple_explanation": "वस्तूवर प्रयुक्त केलेले बल हे तिच्या वस्तुमान (m) आणि त्वरण (a) यांच्या गुणाकाराएवढे असते.",
        "remediation_expl": "बल म्हणजे वस्तूची गती बदलणारे कारण. F = m × a.",
        "gap": "बल आणि वेग यांमधील फरक समजून घेणे गरजेचे आहे.",
        "revision": ["F = m × a (Newton's second law)", "SI एकक: न्यूटन (N)"],
        "hint": "F = m × ? हे सूत्र आठवा.",
        "reassess_inst": "सराव पूर्ण केल्यानंतर खालील पुनर्मूल्यांकन प्रश्नांची उत्तरे द्या.",
        "tutor_answer": "न्यूटनचा दुसरा नियम F = m × a सांगतो. उदाहरणार्थ, 2 kg वस्तूला 3 m/s² त्वरण देण्यासाठी 6 N बल लागते.",
        "tutor_followup": "जर वस्तुमान दुप्पट केले तर बलावर काय परिणाम होईल?",
    },
    "Urdu": {
        "title": "قوت اور حرکت کوئز",
        "topic": "نیوٹن کے قوانین",
        "q_text": "نیوٹن کے دوسرے قانون کے مطابق قوت (Force) کیا ہے؟",
        "options": ["کمیت × اسراع (m × a)", "کمیت + رفتار", "رفتار ÷ وقت", "فاصلہ × وقت"],
        "concept": "قوت (Force)",
        "feedback": "درست جواب! F = m × a نیوٹن کا دوسرا قانون ہے۔",
        "wrong_feedback": "غلط جواب۔ قوت کمیت اور اسراع کا حاصل ضرب (F = m × a) ہوتی ہے۔",
        "simple_explanation": "کسی جسم پر لگنے والی قوت اس کی کمیت (m) اور اسراع (a) کے حاصل ضرب کے برابر ہوتی ہے۔",
        "remediation_expl": "قوت وہ اثر ہے جو کسی جسم کی حرکت کی حالت تبدیل کرتا ہے۔ F = m × a۔",
        "gap": "قوت اور رفتار کے درمیان فرق کو واضح طور پر سمجھنا ضروری ہے۔",
        "revision": ["F = m × a (Newton's second law)", "SI اکائی: نیوٹن (N)"],
        "hint": "فارمولا F = m × ? یاد کریں۔",
        "reassess_inst": "مشق مکمل کرنے کے بعد نیچے دیے گئے دوبارہ جانچ کے سوالات کے جوابات دیں۔",
        "tutor_answer": "نیوٹن کا دوسرا قانون F = m × a بیان کرتا ہے۔ مثال کے طور پر 2 kg جسم میں 3 m/s² اسراع پیدا کرنے کے لیے 6 N قوت درکار ہوتی ہے۔",
        "tutor_followup": "اگر کمیت دگنی ہو جائے تو قوت پر کیا اثر پڑے گا؟",
    },
}


def _register(client: TestClient, email: str, role: str, name: str) -> dict:
    res = client.post(
        "/api/auth/register",
        json={
            "name": name,
            "email": email,
            "password": "secure-learning-password",
            "role": role,
        },
    )
    assert res.status_code == 201
    return res.json()


def _make_sample_pdf_bytes() -> bytes:
    buf = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=300)
    writer.write(buf)
    return buf.getvalue()


def test_supported_languages_and_script_detection():
    langs = multilingual.list_supported_languages()
    assert len(langs) == 8
    assert [l["name"] for l in langs] == [item[0] for item in ALL_8_LANGUAGES]
    urdu = next(l for l in langs if l["name"] == "Urdu")
    assert urdu["direction"] == "rtl"
    assert urdu["native_name"] == "اردو"
    for item in langs:
        if item["name"] != "Urdu":
            assert item["direction"] == "ltr"

    for name, _tag, _dir, sample_text in ALL_8_LANGUAGES:
        assert multilingual.detect_language(sample_text, preferred_hint=name) == name


def test_language_preference_default_and_persistence_across_logout_login(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DATABASE_PATH", tmp_path / "learnmate.sqlite3")
    with TestClient(app) as client:
        _register(client, "langstudent@example.test", "student", "Kiran")

        # Default for student without saved preference must be English
        default_res = client.get("/api/student/language")
        assert default_res.status_code == 200
        assert default_res.json()["preferred_language"] == "English"
        assert default_res.json()["direction"] == "ltr"

        # Unsupported language rejected
        bad = client.put("/api/student/language", json={"language": "Klingon"})
        assert bad.status_code == 422

        # Save each of the 8 languages and verify Urdu RTL & persistence across logout/login
        for name, tag, direction, _sample in ALL_8_LANGUAGES:
            upd = client.put("/api/student/language", json={"language": name})
            assert upd.status_code == 200
            assert upd.json()["preferred_language"] == name
            assert upd.json()["language_tag"] == tag
            assert upd.json()["direction"] == direction

        # Leave preference as Urdu, logout, and sign back in
        client.put("/api/student/language", json={"language": "Urdu"})
        assert client.post("/api/auth/logout").status_code == 200
        login_res = client.post(
            "/api/auth/login",
            json={"email": "langstudent@example.test", "password": "secure-learning-password"},
        )
        assert login_res.status_code == 200

        after_login = client.get("/api/student/language")
        assert after_login.status_code == 200
        assert after_login.json()["preferred_language"] == "Urdu"
        assert after_login.json()["language_tag"] == "ur-IN"
        assert after_login.json()["direction"] == "rtl"
        prefs = client.get("/api/preferences/communication").json()
        assert prefs["output_language"] == "ur-IN"


def test_all_eight_languages_quiz_evaluation_remediation_and_tutor(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DATABASE_PATH", tmp_path / "learnmate.sqlite3")
    monkeypatch.setattr(materials, "UPLOAD_DIR", tmp_path / "uploads")

    def multilingual_ai_router(instructions: str, payload: dict):
        task = payload.get("task")
        if task == "localize_quiz":
            target = payload["target_language"]
            fx = LOCALIZED_FIXTURES[target]
            return {
                "quiz_title": fx["title"],
                "quiz_topic": fx["topic"],
                "questions": [
                    {
                        "question_id": q["question_id"],
                        "question_text": fx["q_text"],
                        "options": fx["options"] if q["question_type"] == "mcq" else [],
                        "concept": fx["concept"],
                    }
                    for q in payload["questions"]
                ],
            }
        if "requested_count" in payload:
            return {
                "sufficient_information": True,
                "reason": "",
                "questions": [
                    {
                        "question_text": "According to Newton's second law, what equals Force?",
                        "question_type": "mcq",
                        "options": [
                            "Mass × Acceleration (m × a)",
                            "Mass + Velocity",
                            "Velocity ÷ Time",
                            "Distance × Time",
                        ],
                        "correct_answer": "Mass × Acceleration (m × a)",
                        "explanation": "Newton's second law defines F = m × a.",
                        "concept": "Force",
                        "source_material_title": "forces",
                    }
                ],
            }
        if "items" in payload and "quiz" in payload:
            lang = payload.get("language", "English")
            fx = LOCALIZED_FIXTURES.get(lang)
            evals = []
            for item in payload["items"]:
                correct = item["student_answer"] == item["expected_answer"]
                evals.append(
                    {
                        "question_id": item["question_id"],
                        "is_correct": correct,
                        "score": 1.0 if correct else 0.0,
                        "reasoning_quality": "strong" if item["student_reasoning"] else "missing",
                        "feedback": (
                            (fx["feedback"] if fx else "Correct! F = m × a.")
                            if correct
                            else (fx["wrong_feedback"] if fx else "Incorrect. F = m × a.")
                        ),
                        "simple_explanation": fx["simple_explanation"] if fx else "Force equals mass times acceleration.",
                        "reasoning_evaluation": fx["feedback"] if fx else "Reasoning evaluated.",
                        "example": "2 kg × 3 m/s² = 6 N",
                        "misconceptions": [] if correct else ["Confused force with velocity"],
                    }
                )
            return {"evaluations": evals}
        if "session_mode" in payload:
            lang = payload.get("language", "English")
            fx = LOCALIZED_FIXTURES.get(lang)
            return {
                "explanation_text": fx["remediation_expl"] if fx else "Force equals mass times acceleration.",
                "learning_gap_explanation": fx["gap"] if fx else "Clarify force vs velocity.",
                "concept_revision": fx["revision"] if fx else ["F = m × a", "Unit: Newton (N)"],
                "reassessment_instructions": fx["reassess_inst"] if fx else "Complete practice and take reassessment.",
                "material_examples": ["2 kg × 3 m/s² = 6 N"],
                "practice_questions": [
                    {
                        "concept": payload["target_concepts"][0],
                        "question": fx["q_text"] if fx else "What is F = m × a?",
                        "question_type": "short_answer",
                        "options": [],
                        "hint": fx["hint"] if fx else "Recall F = m × a.",
                        "expected_answer": "6 N",
                        "explanation": fx["simple_explanation"] if fx else "2 × 3 = 6 N.",
                    }
                ],
            }
        if "target_concepts" in payload and "study_materials" in payload:
            lang = payload.get("language", "English")
            fx = LOCALIZED_FIXTURES.get(lang)
            return {
                "reassessment_instructions": fx["reassess_inst"] if fx else "Answer carefully.",
                "questions": [
                    {
                        "concept": payload["target_concepts"][0],
                        "question": fx["q_text"] if fx else "Which formula defines Force?",
                        "question_type": "short_answer",
                        "options": [],
                        "expected_answer": "F = m × a",
                        "explanation": fx["simple_explanation"] if fx else "F = m × a.",
                    }
                ],
            }
        if "items" in payload:
            lang = payload.get("language", "English")
            fx = LOCALIZED_FIXTURES.get(lang)
            return {
                "evaluations": [
                    {
                        "question_id": item["question_id"],
                        "is_correct": True,
                        "score": 1.0,
                        "feedback": fx["feedback"] if fx else "Great job!",
                        "simple_explanation": fx["simple_explanation"] if fx else "F = m × a.",
                    }
                    for item in payload["items"]
                ]
            }
        if "student_message" in payload:
            lang = payload.get("language", "English")
            fx = LOCALIZED_FIXTURES.get(lang)
            return {
                "answer": fx["tutor_answer"] if fx else "Force equals mass times acceleration (F = m × a).",
                "follow_up_question": fx["tutor_followup"] if fx else "What happens if mass doubles?",
            }
        # Practice submission evaluation
        lang = payload.get("language", "English")
        fx = LOCALIZED_FIXTURES.get(lang)
        return {
            "is_correct": True,
            "score": 1.0,
            "reasoning_quality": "strong",
            "feedback": fx["feedback"] if fx else "Correct practice answer.",
            "simple_explanation": fx["simple_explanation"] if fx else "2 × 3 = 6 N.",
        }

    monkeypatch.setattr(main, "generate_json", multilingual_ai_router)

    with TestClient(app) as teacher, TestClient(app) as student:
        _register(teacher, "mteacher@example.test", "teacher", "Prof. Meera")
        _register(student, "mstudent@example.test", "student", "Aarav")

        cls = teacher.post("/api/classrooms", json={"name": "Physics", "subject": "Physics"}).json()
        cid = cls["id"]
        student.post("/api/classrooms/join", json={"code": cls["invitation_code"]})

        mat = teacher.post(
            f"/api/classrooms/{cid}/resources/upload",
            files={"file": ("forces.txt", b"Newton's second law: Force equals mass times acceleration (F = m * a).", "text/plain")},
        ).json()

        quiz = teacher.post(
            "/api/teacher/quizzes/generate",
            json={
                "classroom_id": cid,
                "resource_ids": [mat["id"]],
                "topic": "Newton's Laws",
                "num_questions": 1,
                "difficulty": "medium",
                "question_format": "mcq",
                "passing_mark": 1,
            },
        ).json()
        qid = quiz["id"]
        question_id = quiz["questions"][0]["id"]
        teacher.post(f"/api/teacher/quizzes/{qid}/publish")

        convo = student.post("/api/ai/conversations", json={"classroom_resource_id": mat["id"]}).json()

        for lang_name, lang_tag, direction, sample_question in ALL_8_LANGUAGES:
            # 1. Switch student language
            pref = student.put("/api/student/language", json={"language": lang_name})
            assert pref.status_code == 200
            assert pref.json()["preferred_language"] == lang_name

            # 2. Fetch classroom quiz -> localized for student without passing query param
            q_res = student.get(f"/api/quizzes/{qid}")
            assert q_res.status_code == 200
            q_data = q_res.json()
            assert q_data["language"] == lang_name
            assert q_data["language_tag"] == lang_tag
            assert q_data["text_direction"] == direction
            localized_q = q_data["questions"][0]
            assert len(localized_q["options"]) == 4
            assert localized_q["option_values"][0] == "Mass × Acceleration (m × a)"
            if lang_name in LOCALIZED_FIXTURES:
                assert localized_q["question_text"] == LOCALIZED_FIXTURES[lang_name]["q_text"]
                assert localized_q["options"] == LOCALIZED_FIXTURES[lang_name]["options"]

            # Teacher's own view remains unchanged in English
            t_view = teacher.get(f"/api/teacher/quizzes/{qid}").json()
            assert t_view["questions"][0]["question_text"] == "According to Newton's second law, what equals Force?"
            assert t_view["questions"][0]["correct_answer"] == "Mass × Acceleration (m × a)"

            # 3. Submit WRONG localized option (index 1) -> triggers evaluation & remediation in lang_name
            wrong_localized_option = localized_q["options"][1]
            fail_res = student.post(
                f"/api/quizzes/{qid}/attempt",
                json={
                    "answers": [
                        {"question_id": question_id, "answer": wrong_localized_option, "reasoning": sample_question}
                    ],
                },
            )
            assert fail_res.status_code == 201
            fail_data = fail_res.json()
            assert fail_data["passed"] is False
            assert fail_data["language"] == lang_name
            assert fail_data["text_direction"] == direction
            if lang_name in LOCALIZED_FIXTURES:
                assert fail_data["answers"][0]["feedback"] == LOCALIZED_FIXTURES[lang_name]["wrong_feedback"]
                rem = fail_data["remediation_session"]
                assert rem["language"] == lang_name
                assert rem["text_direction"] == direction
                assert rem["explanation_text"] == LOCALIZED_FIXTURES[lang_name]["remediation_expl"]
                assert rem["learning_gap_explanation"] == LOCALIZED_FIXTURES[lang_name]["gap"]
                assert rem["reassessment_instructions"] == LOCALIZED_FIXTURES[lang_name]["reassess_inst"]
                assert rem["practice_questions"][0]["hint"] == LOCALIZED_FIXTURES[lang_name]["hint"]
            else:
                rem = fail_data["remediation_session"]

            # 4. Practice submission + Reassessment in lang_name
            prac_res = student.post(
                f"/api/remediation/{rem['id']}/practice/submit",
                json={
                    "question_id": rem["practice_questions"][0]["id"],
                    "answer": "6 N",
                    "reasoning": sample_question,
                },
            )
            assert prac_res.status_code == 200
            assert prac_res.json()["language"] == lang_name

            re_start = student.post(f"/api/remediation/{rem['id']}/reassessment/start")
            assert re_start.status_code == 200
            re_sub = student.post(
                f"/api/remediation/{rem['id']}/reassessment/submit",
                json={
                    "answers": [
                        {
                            "question_id": re_start.json()["reassessment_questions"][0]["id"],
                            "answer": "F = m × a",
                            "reasoning": sample_question,
                        }
                    ]
                },
            )
            assert re_sub.status_code == 200
            assert re_sub.json()["reassessment_passed"] is True

            # 5. Submit RIGHT localized option (index 0) -> underlying canonical grading still passes!
            right_localized_option = localized_q["options"][0]
            pass_res = student.post(
                f"/api/quizzes/{qid}/attempt",
                json={
                    "answers": [
                        {"question_id": question_id, "answer": right_localized_option, "reasoning": sample_question}
                    ],
                },
            )
            assert pass_res.status_code == 201
            assert pass_res.json()["passed"] is True
            assert pass_res.json()["answers"][0]["is_correct"] is True

            # 6. AI Tutor accepts question in lang_name and responds in lang_name
            tutor_res = student.post(
                f"/api/ai/conversations/{convo['id']}/messages",
                json={"message": sample_question},
            )
            assert tutor_res.status_code == 201
            t_data = tutor_res.json()
            assert t_data["response_language"] == lang_name
            assert t_data["text_direction"] == direction
            assert t_data["detected_input_language"] == lang_name
            if lang_name in LOCALIZED_FIXTURES:
                assert LOCALIZED_FIXTURES[lang_name]["tutor_answer"] in t_data["assistant_message"]["content"]
                assert t_data["follow_up_question"] == LOCALIZED_FIXTURES[lang_name]["tutor_followup"]


def test_original_pdf_preserved_viewable_downloadable_and_explained_in_student_language(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(database, "DATABASE_PATH", tmp_path / "learnmate.sqlite3")
    monkeypatch.setattr(materials, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(
        main,
        "extract_material_text",
        lambda _content, _mt: "Photosynthesis uses chlorophyll and sunlight to produce glucose and oxygen.",
    )
    monkeypatch.setattr(
        main,
        "generate_json",
        lambda _inst, payload: {
            "explanation": f"[{payload['language']}] کلوروفل سورج کی روشنی جذب کرتا ہے۔"
            if payload["language"] == "Urdu"
            else f"[{payload['language']}] Chlorophyll absorbs sunlight for photosynthesis.",
            "key_concepts": ["Chlorophyll", "Light energy"],
            "examples": ["Green leaves convert light into chemical energy."],
        },
    )

    pdf_bytes = _make_sample_pdf_bytes()
    with TestClient(app) as teacher, TestClient(app) as student, TestClient(app) as outsider:
        _register(teacher, "pdf_t@example.test", "teacher", "Prof. PDF")
        _register(student, "pdf_s@example.test", "student", "Zara")
        _register(outsider, "pdf_out@example.test", "student", "Outsider")
        cls = teacher.post("/api/classrooms", json={"name": "Botany", "subject": "Biology"}).json()
        cid = cls["id"]
        student.post("/api/classrooms/join", json={"code": cls["invitation_code"]})

        upload = teacher.post(
            f"/api/classrooms/{cid}/resources/upload",
            data={"title": "Chlorophyll Slides", "ai_processing_consent": "true"},
            files={"file": ("slides.pdf", pdf_bytes, "application/pdf")},
        )
        assert upload.status_code == 201
        rid = upload.json()["id"]

        # Student classroom resource listing must NOT expose extracted PDF text
        student_list = student.get(f"/api/classrooms/{cid}/resources")
        assert student_list.status_code == 200
        pdf_item = student_list.json()[0]
        assert pdf_item["is_pdf"] is True
        assert pdf_item["original_filename"] == "slides.pdf"
        assert pdf_item["content"] == ""
        assert pdf_item["preview_url"].endswith(f"/resources/{rid}/download?preview=true")
        assert pdf_item["download_url"].endswith(f"/resources/{rid}/download")

        # Teacher listing still includes extracted text for teacher material preview
        teacher_list = teacher.get(f"/api/classrooms/{cid}/resources")
        assert teacher_list.status_code == 200
        assert "Photosynthesis uses chlorophyll" in teacher_list.json()[0]["content"]

        # Non-member student is blocked from PDF list, preview, download, and explain
        assert outsider.get(f"/api/classrooms/{cid}/resources").status_code == 404
        assert outsider.get(f"/api/classrooms/{cid}/resources/{rid}/download?preview=true").status_code == 404
        assert outsider.get(f"/api/classrooms/{cid}/resources/{rid}/download").status_code == 404
        assert outsider.post(f"/api/classrooms/{cid}/resources/{rid}/explain", json={}).status_code == 404

        # Original PDF binary preserved for both inline view and attachment download
        preview_res = student.get(f"/api/classrooms/{cid}/resources/{rid}/download?preview=true")
        assert preview_res.status_code == 200
        assert preview_res.headers["content-type"] == "application/pdf"
        assert "inline" in preview_res.headers["content-disposition"]
        assert preview_res.content == pdf_bytes

        download_res = student.get(f"/api/classrooms/{cid}/resources/{rid}/download")
        assert download_res.status_code == 200
        assert download_res.headers["content-type"] == "application/pdf"
        assert "attachment" in download_res.headers["content-disposition"]
        assert download_res.content == pdf_bytes

        # Explain PDF content in student's preferred language (Urdu RTL) using internal extracted text
        student.put("/api/student/language", json={"language": "Urdu"})
        explain_res = student.post(f"/api/classrooms/{cid}/resources/{rid}/explain", json={})
        assert explain_res.status_code == 200
        exp = explain_res.json()
        assert exp["language"] == "Urdu"
        assert exp["text_direction"] == "rtl"
        assert "کلوروفل" in exp["explanation"]


def test_multilingual_ai_fallbacks_do_not_break_quiz_or_pdf(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DATABASE_PATH", tmp_path / "learnmate.sqlite3")
    monkeypatch.setattr(materials, "UPLOAD_DIR", tmp_path / "uploads")

    with TestClient(app) as teacher, TestClient(app) as student:
        _register(teacher, "fb_t@example.test", "teacher", "Teacher FB")
        _register(student, "fb_s@example.test", "student", "Student FB")
        cls = teacher.post("/api/classrooms", json={"name": "Math", "subject": "Math"}).json()
        cid = cls["id"]
        student.post("/api/classrooms/join", json={"code": cls["invitation_code"]})
        mat = teacher.post(
            f"/api/classrooms/{cid}/resources/upload",
            files={
                "file": (
                    "math.txt",
                    b"Basic arithmetic addition: 2 + 2 equals 4, and 3 + 5 equals 8.",
                    "text/plain",
                )
            },
        ).json()

        monkeypatch.setattr(
            main,
            "generate_json",
            lambda _i, _p: {
                "sufficient_information": True,
                "reason": "",
                "questions": [
                    {
                        "question_text": "What is 2 + 2?",
                        "question_type": "mcq",
                        "options": ["3", "4", "5", "6"],
                        "correct_answer": "4",
                        "explanation": "2 + 2 = 4.",
                        "concept": "Addition",
                        "source_material_title": "math",
                    }
                ],
            },
        )
        quiz = teacher.post(
            "/api/teacher/quizzes/generate",
            json={
                "classroom_id": cid,
                "resource_ids": [mat["id"]],
                "topic": "Addition",
                "num_questions": 1,
                "difficulty": "easy",
                "question_format": "mcq",
                "passing_mark": 1,
            },
        ).json()
        qid = quiz["id"]
        question_id = quiz["questions"][0]["id"]
        teacher.post(f"/api/teacher/quizzes/{qid}/publish")

        # Now simulate AI failure
        def broken_ai(_i, _p):
            raise ai.AIUnavailableError("Simulated provider outage")

        monkeypatch.setattr(main, "generate_json", broken_ai)
        student.put("/api/student/language", json={"language": "Hindi"})

        # Quiz loading falls back gracefully instead of returning 502/503
        q_res = student.get(f"/api/quizzes/{qid}")
        assert q_res.status_code == 200
        assert q_res.json()["localization_fallback"] is True
        assert q_res.json()["questions"][0]["question_text"] == "What is 2 + 2?"

        # MCQ quiz evaluation falls back deterministically
        sub_res = student.post(
            f"/api/quizzes/{qid}/attempt",
            json={"answers": [{"question_id": question_id, "answer": "4", "reasoning": "2+2=4"}]},
        )
        assert sub_res.status_code == 201
        assert sub_res.json()["passed"] is True
        assert sub_res.json()["ai_fallback"] is True

        # PDF/resource explanation falls back gracefully to document excerpt
        exp_res = student.post(f"/api/classrooms/{cid}/resources/{mat['id']}/explain", json={})
        assert exp_res.status_code == 200
        assert exp_res.json()["fallback"] is True
        assert "2 + 2 equals 4" in exp_res.json()["explanation"]


def test_multilingual_migration_preserves_existing_records(tmp_path, monkeypatch):
    db_path = tmp_path / "legacy_multilingual.sqlite3"
    monkeypatch.setattr(database, "DATABASE_PATH", db_path)
    with sqlite3.connect(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE users (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                role TEXT NOT NULL CHECK (role IN ('student', 'teacher')),
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE student_profiles (
                user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                education_level TEXT NOT NULL DEFAULT '',
                subjects_json TEXT NOT NULL DEFAULT '[]',
                interests TEXT NOT NULL DEFAULT '',
                learning_goals_json TEXT NOT NULL DEFAULT '[]',
                preferred_language TEXT NOT NULL DEFAULT 'English',
                learning_preferences_json TEXT NOT NULL DEFAULT '[]',
                study_availability TEXT NOT NULL DEFAULT '',
                onboarding_completed INTEGER NOT NULL DEFAULT 0,
                onboarding_skipped INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL
            );
            INSERT INTO users VALUES ('s1', 'Old Student', 'old@example.test', 'student', 'hash', '2026-12-01T00:00:00Z');
            INSERT INTO student_profiles VALUES ('s1', 'School', '["Science"]', '', '[]', 'Tamil', '[]', '', 1, 0, '2026-12-01T00:00:00Z');
            """
        )
    database.initialize_database()
    with database.connect() as conn:
        tables = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert "quiz_question_localizations" in tables
        lang = multilingual.get_user_preferred_language(conn, "s1")
        assert lang.name == "Tamil"
        assert lang.tag == "ta-IN"


def test_frontend_contains_all_8_languages_rtl_and_pdf_viewer():
    root = Path(__file__).resolve().parents[1]
    html = (root / "frontend" / "index.html").read_text(encoding="utf-8")
    js = (root / "frontend" / "app.js").read_text(encoding="utf-8")
    css = (root / "frontend" / "styles.css").read_text(encoding="utf-8")

    assert 'id="student-preferred-language"' in html
    for name, tag, _dir, _ in ALL_8_LANGUAGES:
        assert name in js
        assert tag in js
    for native in ["ಕನ್ನಡ", "हिन्दी", "தமிழ்", "తెలుగు", "മലയാളം", "मराठी", "اردو"]:
        assert native in js

    assert '[dir="rtl"]' in css
    assert "pdf-preview-frame" in js
    assert "pdf-file-icon" in js
    assert "View PDF" in js
    assert "Open PDF" in js
    assert "Download PDF" in js
    assert "if (isPdf)" in js


def test_ai_tutor_send_button_enter_key_loading_and_errors():
    import subprocess

    root = Path(__file__).resolve().parents[1]
    node_script = r"""
const fs = require("fs");
const vm = require("vm");
const assert = require("assert");

const html = fs.readFileSync(process.argv[1], "utf8");
const js = fs.readFileSync(process.argv[2], "utf8");

// Collect all element IDs present in index.html
const idSet = new Set();
for (const m of html.matchAll(/id="([^"]+)"/g)) idSet.add(m[1]);

class FakeElement {
  constructor(tagName = "div", id = "") {
    this.tagName = tagName.toUpperCase();
    this.id = id;
    this.children = [];
    this.className = "";
    this.hidden = false;
    this.disabled = false;
    this.readOnly = false;
    this.value = "";
    this._text = "";
    this.innerHTML = "";
    this.type = "";
    this.name = "";
    this.dir = "ltr";
    this.dataset = {};
    this.attributes = {};
    this.listeners = {};
    this.options = [];
    this.elements = new Proxy({}, {
      get: (target, prop) => {
        if (!target[prop]) target[prop] = new FakeElement("input");
        return target[prop];
      }
    });
    this.classList = {
      _set: new Set(),
      add: (...c) => c.forEach((x) => this.classList._set.add(x)),
      remove: (...c) => c.forEach((x) => this.classList._set.delete(x)),
      toggle: (c, force) => {
        if (force === undefined) {
          if (this.classList._set.has(c)) this.classList._set.delete(c);
          else this.classList._set.add(c);
        } else if (force) this.classList._set.add(c);
        else this.classList._set.delete(c);
      },
      contains: (c) => this.classList._set.has(c),
    };
  }
  get firstChild() { return this.children[0] || null; }
  get textContent() {
    if (this.children.length) return this.children.map((c) => c.textContent).join("");
    return this._text;
  }
  set textContent(val) {
    this.children = [];
    this._text = val == null ? "" : String(val);
  }
  append(...nodes) {
    for (const n of nodes) {
      if (typeof n === "string") this._text += n;
      else if (n) { n.parentNode = this; this.children.push(n); }
    }
  }
  insertBefore(node) { this.children.unshift(node); }
  replaceChildren(...nodes) { this.children = []; this.append(...nodes); }
  remove() {
    if (this.parentNode) {
      this.parentNode.children = this.parentNode.children.filter((c) => c !== this);
    }
  }
  add(opt) { this.options.push(opt); if (!this.value) this.value = opt.value; }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  dispatchEvent(ev) {
    ev.currentTarget = this;
    ev.target = ev.target || this;
    ev.preventDefault = ev.preventDefault || (() => { ev.defaultPrevented = true; });
    for (const fn of this.listeners[ev.type] || []) fn(ev);
  }
  requestSubmit(submitter) {
    this.dispatchEvent({ type: "submit", submitter });
  }
  setAttribute(k, v) { this.attributes[k] = String(v); }
  getAttribute(k) { return this.attributes[k] ?? null; }
  focus() { this.focused = true; }
  closest() { return null; }
  querySelector(sel) {
    if (sel === 'button[type="submit"]' || sel === "#tutor-send-button") {
      return byIdMap.get("tutor-send-button") || new FakeElement("button");
    }
    if (sel === ".empty-state") return this.children.find((c) => c.className.includes("empty-state")) || null;
    return null;
  }
  querySelectorAll(sel) {
    if (sel.includes("tutor-pending-user")) {
      return this.children.filter((c) => c.className.includes("tutor-pending-user") || c.className.includes("tutor-loading-bubble"));
    }
    return [];
  }
}

const byIdMap = new Map();
for (const id of idSet) {
  const tag = id.includes("form") ? "form" : id.includes("input") ? "textarea" : id.includes("language") || id.includes("select") || id.includes("mode") || id.includes("source") ? "select" : "div";
  byIdMap.set(id, new FakeElement(tag, id));
}
// Ensure tutor-mode defaults to "general"
byIdMap.get("tutor-mode").value = "general";

const fetchCalls = [];
let nextMessageFail = false;
let resolvePendingSend = null;
const conversationsStore = [];
const messagesByConvo = {};

async function fakeFetch(url, opts = {}) {
  const method = (opts.method || "GET").toUpperCase();
  const body = opts.body && typeof opts.body === "string" ? JSON.parse(opts.body) : null;
  fetchCalls.push({ url, method, body });

  const jsonRes = (status, data) => ({
    ok: status >= 200 && status < 300,
    status,
    headers: { get: (k) => (k.toLowerCase() === "content-type" ? "application/json" : "") },
    json: async () => data,
  });

  if (url === "/api/health") return jsonRes(200, { status: "ok" });
  if (url === "/api/auth/session") return jsonRes(200, { authenticated: false, user: null });
  if (url === "/api/ai/status") return jsonRes(200, { provider: "gemini", model: "gemini-2.0-flash", configured: true, availability: "unverified" });

  if (url === "/api/ai/conversations" && method === "POST") {
    const convo = { id: "general:c1", topic_id: null, source_type: "general", source_title: "", title: "General learning", created_at: "2026-12-05T00:00:00Z" };
    conversationsStore.push(convo);
    messagesByConvo[convo.id] = [];
    return jsonRes(201, convo);
  }
  if (url === "/api/ai/conversations" && method === "GET") return jsonRes(200, conversationsStore);
  if (url.endsWith("/messages") && method === "GET") {
    const cid = decodeURIComponent(url.split("/")[4]);
    return jsonRes(200, messagesByConvo[cid] || []);
  }
  if (url.endsWith("/messages") && method === "POST") {
    if (resolvePendingSend) {
      await new Promise((r) => { resolvePendingSend = r; });
    }
    if (nextMessageFail) {
      return jsonRes(503, { detail: "Gemini is temporarily busy." });
    }
    const cid = decodeURIComponent(url.split("/")[4]);
    const list = (messagesByConvo[cid] ||= []);
    const sMsg = { id: "s" + (list.length + 1), role: "student", content: body.message, created_at: "2026-12-05T00:00:01Z" };
    const aMsg = { id: "a" + (list.length + 1), role: "assistant", content: `[${body.language}] Answer to: ${body.message}`, created_at: "2026-12-05T00:00:02Z" };
    list.push(sMsg, aMsg);
    return jsonRes(201, { student_message: sMsg, assistant_message: aMsg, follow_up_question: "" });
  }
  return jsonRes(200, {});
}

const documentObj = {
  documentElement: new FakeElement("html"),
  body: new FakeElement("body"),
  getElementById: (id) => byIdMap.get(id) || null,
  createElement: (tag) => new FakeElement(tag),
  querySelector: () => new FakeElement("button"),
  querySelectorAll: () => [],
  addEventListener: () => {},
};

const ctx = {
  console,
  window: {
    location: { port: "8000", protocol: "http:", hostname: "localhost" },
    addEventListener: () => {},
    clearTimeout: () => {},
    setTimeout: (fn) => 1,
    Option: function(text, value) { return { text, value: value ?? text }; },
  },
  document: documentObj,
  Option: function(text, value) { return { text, value: value ?? text }; },
  Headers: class { constructor() {} set() {} },
  FormData: class {},
  File: class {},
  Event: class { constructor(type, opts) { this.type = type; Object.assign(this, opts); } },
  fetch: fakeFetch,
  performance: { now: () => 0 },
  setTimeout,
  clearTimeout,
};
ctx.window.document = documentObj;

vm.createContext(ctx);
vm.runInContext(js, ctx);

(async () => {
  // Wait for startup initialize() & setAIStatus()
  await new Promise((r) => setTimeout(r, 30));
  vm.runInContext('state.user = { id: "u1", name: "Test", role: "student" }; state.ai = { provider: "gemini", model: "gemini-2.0-flash", configured: true };', ctx);
  vm.runInContext('setAIStatus(state.ai);', ctx);

  const input = byIdMap.get("tutor-input");
  const form = byIdMap.get("tutor-form");
  const sendBtn = byIdMap.get("tutor-send-button");
  const thread = byIdMap.get("tutor-thread");
  const tutorLang = byIdMap.get("tutor-language");
  const sendErr = byIdMap.get("tutor-send-error");
  const micBtn = byIdMap.get("tutor-mic");

  assert(micBtn.listeners.click && micBtn.listeners.click.length > 0, "Dictate click listener preserved");
  assert(form.listeners.submit && form.listeners.submit.length > 0, "Form submit listener attached");
  assert(input.listeners.keydown && input.listeners.keydown.length > 0, "Input keydown listener attached");

  // 1. Empty message prevented
  input.value = "   ";
  form.requestSubmit(sendBtn);
  await new Promise((r) => setTimeout(r, 10));
  assert(sendErr.hidden === false && sendErr.textContent.includes("Enter a question"), "Empty message shows inline error");
  assert(fetchCalls.filter((c) => c.url.endsWith("/messages")).length === 0, "Empty message did not call backend");

  // 2. Clicking Send without prior conversation auto-creates conversation and sends in Kannada
  tutorLang.value = "Kannada";
  input.value = "ಬಲ ಎಂದರೇನು?";
  form.requestSubmit(sendBtn);
  await new Promise((r) => setTimeout(r, 40));
  const msgPosts1 = fetchCalls.filter((c) => c.url.endsWith("/messages") && c.method === "POST");
  assert.strictEqual(msgPosts1.length, 1);
  assert.strictEqual(msgPosts1[0].body.language, "Kannada");
  assert.strictEqual(msgPosts1[0].body.message, "ಬಲ ಎಂದರೇನು?");
  assert.strictEqual(input.value, "");
  assert(thread.children.some((c) => c.textContent.includes("[Kannada] Answer to: ಬಲ ಎಂದರೇನು?")), "AI response rendered in thread");

  // 3. Pressing Shift+Enter does NOT send
  input.value = "Line 1";
  let shiftPrevented = false;
  input.dispatchEvent({ type: "keydown", key: "Enter", shiftKey: true, isComposing: false, preventDefault: () => { shiftPrevented = true; } });
  assert.strictEqual(shiftPrevented, false);

  // 4. Pressing Enter submits in Urdu with RTL direction + loading bubble + duplicate prevention
  vm.runInContext('applyStudentLanguageUI("Urdu");', ctx);
  assert.strictEqual(input.dir, "rtl");
  assert.strictEqual(thread.dir, "rtl");
  input.value = "قوت کیا ہے؟";
  let holdResolver = null;
  resolvePendingSend = () => {};
  const origFakeFetch = ctx.fetch;
  // Trigger Enter
  input.dispatchEvent({ type: "keydown", key: "Enter", shiftKey: false, isComposing: false });
  await new Promise((r) => setTimeout(r, 10));
  assert(thread.children.some((c) => c.id === "tutor-loading-bubble"), "Loading indicator visible while awaiting AI");
  assert.strictEqual(sendBtn.disabled, true);
  // Duplicate click while sending must be ignored
  form.requestSubmit(sendBtn);
  await new Promise((r) => setTimeout(r, 10));
  // Release response
  const release = resolvePendingSend;
  resolvePendingSend = null;
  release();
  await new Promise((r) => setTimeout(r, 40));
  const msgPosts2 = fetchCalls.filter((c) => c.url.endsWith("/messages") && c.method === "POST");
  assert.strictEqual(msgPosts2.length, 2, "Duplicate click was prevented");
  assert.strictEqual(msgPosts2[1].body.language, "Urdu");
  assert(!thread.children.some((c) => c.id === "tutor-loading-bubble"), "Loading indicator cleared after response");
  const lastBubble = thread.children[thread.children.length - 1];
  assert.strictEqual(lastBubble.dir, "rtl", "Urdu assistant bubble renders RTL");

  // 5. Provider error displays meaningful error and restores Send button
  nextMessageFail = true;
  input.value = "Test error";
  form.requestSubmit(sendBtn);
  await new Promise((r) => setTimeout(r, 40));
  assert(sendErr.hidden === false && sendErr.textContent.includes("Gemini is temporarily busy"), "Provider error displayed");
  assert.strictEqual(sendBtn.disabled, false);

  console.log("TUTOR_DOM_TESTS_PASSED");
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
"""
    res = subprocess.run(
        [
            "node",
            "-e",
            node_script,
            str(root / "frontend" / "index.html"),
            str(root / "frontend" / "app.js"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
    assert "TUTOR_DOM_TESTS_PASSED" in res.stdout
