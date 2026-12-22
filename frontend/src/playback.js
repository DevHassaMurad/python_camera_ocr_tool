/** Keep the selected source-video rate across load, play, resume and browser rate changes. */
export function applyPlaybackSpeed(video, selected) {
  const value = Number(selected)
  const rate = Number.isFinite(value) && value >= 0.25 && value <= 2 ? value : 1
  if (video.defaultPlaybackRate !== rate) video.defaultPlaybackRate = rate
  if (video.playbackRate !== rate) video.playbackRate = rate
  return rate
}
