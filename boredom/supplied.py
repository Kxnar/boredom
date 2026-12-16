"""User-supplied starting boards, indexed by Pacific puzzle date."""

# Only the first displayed clue was visible in the ladder screenshot.
# Remaining clues are original, using the dated ladder's answer words.
BOARDS = {
    "2026-12-15": {
        "binary": {
            "rows": ("000000", "000000", "021120", "020010", "011210", "000000"),
            "links": {(8, 9): False},
        },
        "trails": {
            "rows": ("B·E·H", "LAZRC", "TO·ET", "CRMBA", "H·E·M"),
            "paths": (
                (0, 5, 6, 7, 2),
                (10, 11, 16, 15, 20),
                (22, 17, 18, 13, 8),
                (24, 19, 14, 9, 4),
            ),
        },
        "ladder": {
            "rungs": (
                ("SLIM", "Very small, as chances"),
                ("SLAM", "Shut with a bang"),
                ("SEAM", "Line where two pieces of fabric meet"),
                ("SEAR", "Brown quickly over high heat"),
                ("BEAR", "Endure, as a heavy burden"),
                ("BEAN", 'Word following "coffee" or "kidney"'),
                ("LEAN", "Tilt to one side"),
            ),
            "order": (5, 2, 4, 1, 3),
        },
    }
}
