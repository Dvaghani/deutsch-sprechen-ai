import type { ClockBlock as ClockBlockData } from "../../domain/schemas";
import { GermanWords } from "../GermanWords";
import { SpeakButton } from "../SpeakButton";

export interface ClockBlockProps {
  readonly block: ClockBlockData;
  readonly active?: boolean;
}

const CLOCK_VIEWBOX_SIZE = 120;
const CLOCK_CENTER = 60;
const CLOCK_FACE_RADIUS = 54;
const TICK_OUTER_RADIUS = 48;
const TICK_INNER_RADIUS = 42;
const HOUR_HAND_END_Y = 30;
const MINUTE_HAND_END_Y = 18;
const CENTER_PIN_RADIUS = 3.5;
const HOURS_ON_FACE = 12;
const MINUTES_PER_HOUR = 60;
const DEGREES_PER_HOUR = 30;
const DEGREES_PER_MINUTE = 6;
const HOUR_TICKS = Array.from({ length: HOURS_ON_FACE }, (_, index) => index);

function parseClockAngles(time: string): {
  readonly hourDegrees: number;
  readonly minuteDegrees: number;
} {
  const [hourStr = "0", minuteStr = "0"] = time.split(":");
  const hours = Number.parseInt(hourStr, 10);
  const minutes = Number.parseInt(minuteStr, 10);
  const hourDegrees = ((hours % HOURS_ON_FACE) + minutes / MINUTES_PER_HOUR) * DEGREES_PER_HOUR;
  const minuteDegrees = minutes * DEGREES_PER_MINUTE;
  return { hourDegrees, minuteDegrees };
}

export function ClockBlock({ block, active = false }: ClockBlockProps) {
  const { hourDegrees, minuteDegrees } = parseClockAngles(block.time);

  return (
    <section
      className={`block block-clock${active ? " block--active" : ""}`}
      data-block-type="clock"
      data-active={active ? "true" : "false"}
      aria-label={`Clock showing ${block.time}`}
    >
      <div className="block-clock__face">
        <svg
          viewBox={`0 0 ${String(CLOCK_VIEWBOX_SIZE)} ${String(CLOCK_VIEWBOX_SIZE)}`}
          width="112"
          height="112"
          role="img"
          aria-label={`Analogue clock showing ${block.time}`}
        >
          <circle
            cx={CLOCK_CENTER}
            cy={CLOCK_CENTER}
            r={CLOCK_FACE_RADIUS}
            className="clock-svg__rim"
          />
          {HOUR_TICKS.map((hourIndex) => {
            const angle = hourIndex * DEGREES_PER_HOUR;
            return (
              <line
                key={hourIndex}
                x1={CLOCK_CENTER}
                y1={CLOCK_CENTER - TICK_OUTER_RADIUS}
                x2={CLOCK_CENTER}
                y2={CLOCK_CENTER - TICK_INNER_RADIUS}
                className="clock-svg__tick"
                transform={`rotate(${String(angle)} ${String(CLOCK_CENTER)} ${String(CLOCK_CENTER)})`}
              />
            );
          })}
          <line
            x1={CLOCK_CENTER}
            y1={CLOCK_CENTER}
            x2={CLOCK_CENTER}
            y2={HOUR_HAND_END_Y}
            className="clock-svg__hand clock-svg__hand--hour"
            style={{
              transform: `rotate(${String(hourDegrees)}deg)`,
              transformOrigin: `${String(CLOCK_CENTER)}px ${String(CLOCK_CENTER)}px`,
            }}
          />
          <line
            x1={CLOCK_CENTER}
            y1={CLOCK_CENTER}
            x2={CLOCK_CENTER}
            y2={MINUTE_HAND_END_Y}
            className="clock-svg__hand clock-svg__hand--minute"
            style={{
              transform: `rotate(${String(minuteDegrees)}deg)`,
              transformOrigin: `${String(CLOCK_CENTER)}px ${String(CLOCK_CENTER)}px`,
            }}
          />
          <circle
            cx={CLOCK_CENTER}
            cy={CLOCK_CENTER}
            r={CENTER_PIN_RADIUS}
            className="clock-svg__pin"
          />
        </svg>
      </div>

      <div className="block-clock__readings">
        <div className="block-clock__digital">{block.time}</div>
        <dl className="block-clock__list">
          <div>
            <dt>Formal</dt>
            <div className="de-row">
              <dd lang="de">
                <GermanWords text={block.formal_de} />
              </dd>
              <SpeakButton text={block.formal_de} size="xs" />
            </div>
          </div>
          {block.informal_de !== null ? (
            <div>
              <dt>Everyday</dt>
              <div className="de-row">
                <dd lang="de">
                  <GermanWords text={block.informal_de} />
                </dd>
                <SpeakButton text={block.informal_de} size="xs" />
              </div>
            </div>
          ) : null}
        </dl>
      </div>
    </section>
  );
}
