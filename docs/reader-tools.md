# Figures, PDFs, and audio

Journal article readers and congress abstracts support an accessible figure dialog with zoom, fit, full caption, original-image link, Escape, and focus return. Figure source files, source document text, and rights notices are retained unchanged. Only article figures receive this enhancement; site artwork does not.

Every journal paper has an Original PDF link beside the citation tools, including in the generated HTML without JavaScript. The link uses its versioned PMC Open Data source (`pmcidVersion`). It also populates `citation_pdf_url`. The 230 source URLs previously absent from article metadata were checked with range requests for the PDF signature before rollout; the other 760 match their existing source links. The daily page builder adds the controls to future papers.

Briefing progress is saved locally per original recording URL, shared by the article reader, current issue, search results, and briefing library. Signed CDN redirects are never used as storage keys. Replacing a recording with a new release filename starts fresh. Speed is saved separately. Completed recordings restart; playback never starts automatically on navigation. Storage errors are caught so the native audio controls remain usable.

The compact player controls the existing audio element when it scrolls out of view, and disappears when that player is collapsed or removed. Starting another recording pauses the previous recording. Stopping through the headset still collapses its article player. No account, server-side listening history, or paid API is required.
