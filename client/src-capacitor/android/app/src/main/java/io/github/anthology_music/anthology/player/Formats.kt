package io.github.anthology_music.anthology.player

import android.media.MediaCodecList

/** The types of the audio decoders of this device. */
fun deviceDecoders(): Set<String> = MediaCodecList(MediaCodecList.REGULAR_CODECS)
    .codecInfos
    .filterNot { it.isEncoder }
    .flatMap { it.supportedTypes.toList() }
    .filter { it.startsWith("audio/") }
    .toSet()
