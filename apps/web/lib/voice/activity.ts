/** Samples are this far apart. */
export const TICK_MS = 40;
const STARTS_AFTER = 2;
const ENDS_AFTER = 20;
const QUIETEST = 0.02;
const ABOVE_NOISE = 3;

/**
 * Tells speech from a quiet room by loudness alone. It follows the noise of the room, so a fan
 * doesn't count as a voice. Starts within two samples, and ends after a pause of 0.8 seconds.
 */
export class VoiceActivity {
  talking = false;
  /** Right now, so already false in the pause that `talking` waits out. */
  loud = false;
  private floor = 0.005;
  private run = 0;

  hear(level: number): boolean {
    this.loud = level > Math.max(QUIETEST, this.floor * ABOVE_NOISE);
    // Follows a room that gets quieter at once, and one that gets louder within seconds.
    this.floor += (level - this.floor) * (level < this.floor ? 0.3 : 0.01);
    this.run = this.loud === this.talking ? 0 : this.run + 1;
    if (this.run >= (this.talking ? ENDS_AFTER : STARTS_AFTER)) {
      this.talking = this.loud;
      this.run = 0;
    }
    return this.talking;
  }
}
