(pinchtab) => {
    function text(el) {
        if (pinchtab) return el.textContent.trim();
        const copy = el.cloneNode(true);
        copy.querySelectorAll("img").forEach(img => img.replaceWith("[图片]"));
        return copy.textContent.trim();
    }

    function count(el) {
        const value = el.textContent.trim();
        return pinchtab ? value : parseInt(value.replace(/,/g, "")) || 0;
    }

    const result = {
        question_id: location.pathname.match(/^\/question\/(\d+)(?:\/|$)/)?.[1] || "",
        url: location.href,
        answers: [],
    };
    const title = document.querySelector('.QuestionHeader-title, h1[class*="QuestionHeader"]');
    if (title) result.title = title.textContent.trim();
    const desc = document.querySelector(".QuestionRichText, .QuestionHeader-detail .RichText");
    if (desc) result.description = text(desc);
    const stats = document.querySelectorAll(".NumberBoard-itemValue");
    if (stats[0]) result.followers = count(stats[0]);
    if (stats[1]) result.views = count(stats[1]);
    const header = document.querySelector(".List-headerText span, h4.List-headerText");
    const total = header?.textContent.match(pinchtab ? /\d+/ : /[\d,]+/);
    if (total) result.answer_count = parseInt(total[0].replace(/,/g, ""));
    const topics = document.querySelectorAll(".TopicLink .Popover div, .Tag-content");
    result.topics = Array.from(topics, el => el.textContent.trim()).filter(Boolean);

    // Only the answer's own metadata can identify it. Keep JSON numbers as raw text.
    const excluded = [
        "blockquote", "q", "cite", "pre", "code", ".RichContent-inner", ".RichText", ".ztext", ".RichTextContainer",
        '[class*="Comment" i]', '[class*="Advert" i]', '[class^="Ad"]', '[class*=" Ad"]',
        '[class*="ad-card" i]', '[class*="adcard" i]',
        ".PcCard", ".ad", ".ads", "[data-ad]", "[data-ad-id]", "aside",
    ].join(",");
    const permalinks = [
        'meta[itemprop="url"][content]', ".ContentItem-title a[href]", ".ContentItem-time a[href]",
        "a.ContentItem-title[href]", "a.ContentItem-time[href]", "time a[href]", "a[href]:has(> time)",
    ].join(",");
    const containers = ".AnswerItem, .List-item, .ContentItem";
    const items = Array.from(document.querySelectorAll(".AnswerItem")).filter(item =>
        !item.closest(excluded) && !item.parentElement?.closest(".AnswerItem")
    );
    for (const item of items.slice(0, pinchtab ? 5 : 10)) {
        const own = selector => Array.from(item.querySelectorAll(selector))
            .filter(el => el.closest(containers) === item);
        const ans = {};
        const authors = pinchtab ? ".AuthorInfo-name a, .UserLink-link" : ".AuthorInfo-content .UserLink-link";
        for (const author of own(authors)) {
            if (author.closest(excluded)) continue;
            const name = author.textContent.trim();
            if (name) { ans.author = name; break; }
        }
        const [content] = own(".RichContent-inner .RichText");
        if (content) ans.excerpt = text(content).substring(0, 200);
        const [vote] = own('button[aria-label*="赞同"]');
        if (vote) {
            const votes = (pinchtab ? vote.textContent : vote.getAttribute("aria-label")).match(/\d+/);
            if (votes) ans.upvotes = parseInt(votes[0]);
        }
        if (!ans.author && !ans.excerpt) continue;
        ans.zop = item.getAttribute("data-zop");
        ans.permalinks = own(permalinks)
            .filter(el => !el.closest(excluded) && el.closest(".AnswerItem, [itemscope], [data-zop]") === item)
            .map(el => el.getAttribute(el.matches("meta") ? "content" : "href"));
        result.answers.push(ans);
    }
    return result;
}
