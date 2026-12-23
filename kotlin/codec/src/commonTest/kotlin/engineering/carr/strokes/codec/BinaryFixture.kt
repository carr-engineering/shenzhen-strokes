package engineering.carr.strokes.codec

// M 1 2 L 3.5 4 Q 5 6 7 8 C 9 10 11 12 13 14 Z; medians (1,2), (3.25,4), (5,6.5).
// Radical stroke; repeated component labels 木,木; occurrence index 1.
internal val TEST_ARCHIVE: ByteArray = byteArrayOf(
    72, 90, 66, 49, 1, 0, 0, 0, 12, 0, 0, 0, 59, 0, 0, 0, -93, 52, 75, -22, -18, 104, 0, 0, 0, 0, 0, 0, 59, 0, 0, 0, 1, 3, 3, -26, -100, -88, 3, -26, -100, -88, 5, 11, -120, 70, 4, 10, 6, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 3, 2, 4, -1, -1, -1, -1, 15, 0, 0, 0, 0, 0, 0, 10, 64, 4, 4, -1, -1, -1, -1, 15, 0, 0, 0, 0, 0, 0, 26, 64
)
