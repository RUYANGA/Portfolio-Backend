"""Fixed values: what visitors see when something goes wrong, and the site links the model may use."""

# Messages shown to visitors.
OFFLINE = "The assistant is offline right now. Use the contact form or book a call, and Merci will answer you directly."
UNAVAILABLE = "Sorry, I couldn't answer that just now. Please try again in a moment, or use the contact form."
DECLINED = (
    "Sorry, I can only answer questions about Merci Ruyanga, his engineering capabilities, projects, experience, "
    "education, certifications and contact details."
)
TRUNCATED_NOTE = "\n\n…That's the short version. Ask a follow-up question for more."
INVALID_REQUEST = "That message couldn't be sent. Please try again."

# Pages and sections of the site the assistant may link to.
SITE_LINKS = {
    "About": "/#about",
    "Experience": "/#experience",
    "Projects": "/#projects",
    "Cloud labs": "/#labs",
    "Skills": "/#skills",
    "Education and certifications": "/#credentials",
    "Contact form": "/#contact",
    "Book a call": "/book",
}

# Cache key name for the portfolio context given to the model.
CONTEXT_CACHE_NAME = "assistant-context"
