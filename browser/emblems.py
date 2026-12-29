"""The picture on a card's reading face: one emblem for who or what the card is, a small second mark for which of that character's cards
it is, and a field pattern behind both. All drawn here from plain shapes. The same name always carries the same emblem, so a card is known
across the table before it is read."""

############### Imports and constants

import random
import re
from typing import Any

# Each fits a box about 100 wide and 86 high around 0,0. {c} is the colour of the field, for what is cut out of a shape.
GLYPHS: dict[str, str] = {
    'strawhat': '<path d="M-52 18Q0 42 52 18Q44 6 28 6Q28 -34 0 -34Q-28 -34 -28 6Q-44 6 -52 18Z"/><path d="M-28 4Q0 16 28 4V-6Q0 5 -28 -6Z" fill="{c}"/>',
    'threeswords': '<path d="M-3 -44H3V24H-3ZM-10 24H10V29H-10ZM-3 29H3V43H-3Z"/><path d="M-44 -34L-38 -38L16 22L10 27ZM6 30L20 17L24 21L10 34ZM17 28L22 24L33 36L28 41ZM44 -34L38 -38L-16 22L-10 27ZM-6 30L-20 17L-24 21L-10 34ZM-17 28L-22 24L-33 36L-28 41Z"/>',
    'swords': '<path d="M-42 -40L-33 -42L19 18L10 26ZM2 30L20 13L25 18L7 35ZM18 28L24 22L37 35L31 41ZM42 -40L33 -42L-19 18L-10 26ZM-2 30L-20 13L-25 18L-7 35ZM-18 28L-24 22L-37 35L-31 41Z"/>',
    'katana': '<path d="M-46 30Q4 10 40 -38L45 -34Q14 18 -42 38ZM-30 16L-20 38L-26 41L-36 19Z"/>',
    'greatsword': '<path d="M-7 -44H7L11 14H-11ZM-28 14H28V22H-28ZM-5 22H5V38H-5Z"/><circle cy="41" r="6"/><path d="M-1 -36H1V10H-1Z" fill="{c}"/>',
    'rapier': '<path d="M-44 36L34 -42L38 -38L-40 40ZM-34 14Q-12 14 -14 36Q-32 36 -34 14Z"/>',
    'spear': '<path d="M-3 -12H3V44H-3ZM0 -44L15 -20L0 -8L-15 -20ZM-18 -4H18V2H-18Z"/>',
    'trident': '<path d="M-3 -44H3V44H-3ZM-28 -38H-21V-14Q-21 -4 0 -4Q21 -4 21 -14V-38H28V-12Q28 4 0 4Q-28 4 -28 -12ZM-3 -44L0 -50L3 -44Z"/>',
    'axe': '<path d="M-3 -42H4V44H-3ZM4 -36Q36 -40 44 -10Q26 -14 4 -6ZM-3 -36Q-30 -38 -36 -14Q-20 -16 -3 -8Z"/>',
    'club': '<path d="M-38 38L-31 44L18 -8Q42 -14 42 -34Q38 -46 22 -42Q4 -38 2 -18Z"/><path d="M14 -30L20 -36L24 -30L18 -24ZM26 -20L32 -26L36 -20L30 -14ZM8 -16L14 -20L17 -14L11 -10Z" fill="{c}"/>',
    'fist': '<path d="M-34 -14Q-34 -26 -24 -26Q-22 -36 -12 -34Q-6 -42 4 -36Q14 -40 18 -30Q32 -30 32 -14V8Q32 34 4 36H-6Q-34 34 -34 4Z"/><path d="M-20 -24V-6M-6 -32V-8M10 -34V-8M-32 0H10Q20 0 20 -8" fill="none" stroke="{c}" stroke-width="4"/>',
    'pistol': '<path d="M-44 -22H40V-6H6Q4 10 -10 8L-18 36H-38L-28 -4H-44Z"/><path d="M-6 -4Q-8 2 -14 2L-12 -4Z" fill="{c}"/>',
    'rifle': '<path d="M-48 20L-44 32L-22 22L-14 6L46 -22L44 -28L-18 -2L-30 0ZM-10 6L-4 20L2 17L-3 3Z"/>',
    'cannon': '<path d="M-40 6L22 -34L38 -12L-26 26Q-42 24 -40 6Z"/><circle cx="-8" cy="24" r="16"/><circle cx="-8" cy="24" r="7" fill="{c}"/>',
    'slingshot': '<path d="M-4 6H5V44H-4ZM-34 -36L-26 -40Q-18 -8 0 -4Q18 -8 26 -40L34 -36Q26 4 4 8H-4Q-26 4 -34 -36Z"/><path d="M-30 -38Q0 -8 30 -38" fill="none" stroke="currentColor" stroke-width="3"/><circle cy="-23" r="6"/>',
    'bow': '<path d="M-18 -44Q34 -30 34 0Q34 30 -18 44L-16 37Q22 24 22 0Q22 -24 -16 -37Z"/><path d="M-17 -41V41M-44 0H26" stroke="currentColor" stroke-width="3"/><path d="M-50 0L-38 -7V7Z"/>',
    'flame': '<path d="M0 -46Q6 -26 24 -12Q38 2 30 22Q22 42 0 42Q-24 42 -30 22Q-36 4 -20 -10Q-16 2 -8 4Q-16 -22 0 -46Z"/><path d="M2 6Q16 16 12 28Q8 38 0 37Q-12 36 -12 26Q-10 18 2 6Z" fill="{c}"/>',
    'phoenix': '<path d="M0 -36Q8 -34 8 -24L6 -10Q28 -16 48 -40Q50 -8 22 8Q34 8 40 4Q34 22 8 18L16 42L0 30L-16 42L-8 18Q-34 22 -40 4Q-34 8 -22 8Q-50 -8 -48 -40Q-28 -16 -6 -10L-8 -24Q-8 -34 0 -36Z"/>',
    'snow': '<path d="M-3 -44H3V44H-3Z"/><path d="M-3 -44H3V44H-3Z" transform="rotate(60)"/><path d="M-3 -44H3V44H-3Z" transform="rotate(120)"/><g fill="none" stroke="currentColor" stroke-width="4"><path d="M-11 -36L0 -25L11 -36M-11 36L0 25L11 36"/><path d="M-11 -36L0 -25L11 -36M-11 36L0 25L11 36" transform="rotate(60)"/><path d="M-11 -36L0 -25L11 -36M-11 36L0 25L11 36" transform="rotate(120)"/></g>',
    'bolt': '<path d="M12 -46L-26 6H-4L-14 46L28 -10H6Z"/>',
    'wave': '<path d="M-50 34Q-44 -34 6 -36Q38 -36 44 -8Q30 -22 16 -14Q2 -6 12 10Q22 22 50 18V36Q0 44 -50 34Z"/>',
    'storm': '<path d="M-40 -30Q0 -46 40 -30L36 -20Q0 -34 -34 -18ZM-30 -10Q4 -24 32 -10L26 0Q2 -12 -22 2ZM-16 10Q6 0 22 10L16 20Q4 12 -8 22ZM-4 28Q6 24 12 30L0 46Z"/>',
    'cloud': '<path d="M-44 20A20 20 0 0 1 -28 -14A28 28 0 0 1 24 -20A22 22 0 0 1 40 22Z"/><path d="M-26 32H20M-10 42H34" stroke="currentColor" stroke-width="5"/>',
    'magma': '<path d="M-46 40L-18 -14Q-12 -22 -6 -14Q0 -8 6 -14Q12 -22 18 -14L46 40Z"/><path d="M-9 -12Q-6 14 -14 22Q0 26 2 6Q8 20 18 20Q10 4 9 -12Q4 -4 -9 -12Z" fill="{c}"/><circle cy="-32" r="6"/><circle cx="-18" cy="-38" r="4"/><circle cx="19" cy="-40" r="5"/>',
    'burst': '<path d="M0 -46L9 -17L33 -33L18 -8L48 0L18 9L33 33L9 18L0 46L-9 18L-33 33L-18 9L-48 0L-18 -8L-33 -33L-9 -17Z"/>',
    'eclipse': '<circle r="38"/><circle cx="12" cy="-6" r="29" fill="{c}"/><circle cx="26" cy="-28" r="3"/><circle cx="16" cy="-4" r="4"/>',
    'hourglass': '<path d="M-28 -44H28V-36H-28ZM-28 36H28V44H-28ZM-22 -34H22Q22 -12 5 0Q22 12 22 34H-22Q-22 12 -5 0Q-22 -12 -22 -34Z"/><path d="M-13 -20H13Q8 -8 0 -4Q-8 -8 -13 -20ZM-15 32Q-10 20 0 18Q10 20 15 32Z" fill="{c}"/>',
    'hook': '<path d="M-6 -44H8V4Q8 16 -2 16Q-14 16 -14 2L-26 8Q-26 34 -2 34Q24 34 24 6V-44H34V-52H-6Z" transform="translate(-4 8)"/>',
    'strings': '<path d="M-34 -42L-28 -46L34 -16L30 -10ZM34 -42L28 -46L-34 -16L-30 -10Z"/><path d="M-30 -14V18M-14 -22V34M14 -22V34M30 -14V18" stroke="currentColor" stroke-width="3"/><circle cy="24" r="12"/>',
    'heart': '<path d="M0 40Q-46 8 -40 -16Q-34 -36 -14 -32Q-4 -30 0 -18Q4 -30 14 -32Q34 -36 40 -16Q46 8 0 40Z"/>',
    'heartarrow': '<path d="M0 38Q-42 8 -37 -14Q-31 -32 -13 -29Q-4 -27 0 -16Q4 -27 13 -29Q31 -32 37 -14Q42 8 0 38Z"/><path d="M-50 26L44 -28" stroke="{c}" stroke-width="5"/><path d="M36 -38L52 -34L46 -18Z"/>',
    'scalpel': '<circle r="38" fill="none" stroke="currentColor" stroke-width="6"/><path d="M-26 30L6 -6L16 4L-18 36ZM10 -10L30 -34Q36 -14 20 0Z"/>',
    'skull': '<path d="M-34 -8Q-34 -42 0 -42Q34 -42 34 -8Q34 8 20 14V32H-20V14Q-34 8 -34 -8Z"/><path d="M-22 -8A10 11 0 1 0 -2 -8A10 11 0 1 0 -22 -8M2 -8A10 11 0 1 0 22 -8A10 11 0 1 0 2 -8M0 4L-5 12H5ZM-9 20V32M0 20V32M9 20V32" fill="{c}" stroke="{c}" stroke-width="2"/>',
    'violin': '<path d="M-4 -46H4V-14Q18 -18 18 -4Q18 4 12 8Q24 14 22 28Q18 44 0 44Q-18 44 -22 28Q-24 14 -12 8Q-18 4 -18 -4Q-18 -18 -4 -14Z"/><path d="M-8 14V28M8 14V28M-2 -10V36M2 -10V36" stroke="{c}" stroke-width="2"/><path d="M-44 34L40 -32" stroke="currentColor" stroke-width="4"/>',
    'antlers': '<path d="M-22 4H22V30Q0 42 -22 30ZM-30 -2H30V6H-30Z"/><path d="M-12 -2Q-34 -8 -36 -40M-34 -20L-50 -28M-26 -10L-22 -32M12 -2Q34 -8 36 -40M34 -20L50 -28M26 -10L22 -32" fill="none" stroke="currentColor" stroke-width="7"/><path d="M-4 12H4V18H10V24H4V30H-4V24H-10V18H-4Z" fill="{c}"/>',
    'paw': '<path d="M0 -4Q26 0 26 22Q24 38 0 32Q-24 38 -26 22Q-26 0 0 -4Z"/><ellipse cx="-31" cy="-10" rx="9" ry="13"/><ellipse cx="-12" cy="-28" rx="9" ry="14"/><ellipse cx="12" cy="-28" rx="9" ry="14"/><ellipse cx="31" cy="-10" rx="9" ry="13"/>',
    'dragon': '<path d="M-46 -18Q-18 -46 20 -30L44 -38L34 -18Q50 -6 44 8L18 6Q34 16 24 24Q4 18 -4 4Q-14 22 6 42Q-34 36 -30 4Q-32 -8 -46 -18Z"/><circle cx="20" cy="-14" r="4" fill="{c}"/>',
    'snake': '<path d="M-38 34Q-6 42 -8 22Q-10 8 10 6Q34 2 26 -18Q20 -30 2 -26" fill="none" stroke="currentColor" stroke-width="13"/><path d="M6 -40Q-26 -38 -28 -22Q-20 -12 6 -16Z"/><circle cx="-12" cy="-28" r="3" fill="{c}"/><path d="M-28 -22L-42 -26M-28 -22L-42 -17" stroke="currentColor" stroke-width="3"/>',
    'fish': '<path d="M-44 0Q-14 -32 20 -8L44 -28V28L20 8Q-14 32 -44 0Z"/><circle cx="-24" cy="-3" r="4" fill="{c}"/><path d="M-8 -14Q0 0 -8 14" fill="none" stroke="{c}" stroke-width="4"/>',
    'sawshark': '<path d="M-14 -20Q30 -34 48 2Q30 30 -14 14ZM-52 -6L-14 -10V6ZM14 -26L26 -46L32 -20Z"/><path d="M-44 -8L-42 -16L-36 -9L-32 -18L-28 -10L-22 -19L-18 -11M-44 0L-42 8L-36 2L-32 11L-28 3L-22 12L-18 5"/><circle cx="6" cy="-8" r="4" fill="{c}"/>',
    'tail': '<path d="M0 44Q-22 20 -6 -8L-40 -40Q-14 -44 0 -22Q14 -44 40 -40L6 -8Q22 20 0 44Z"/><path d="M-6 6Q0 12 6 6M-8 18Q0 25 8 18" fill="none" stroke="{c}" stroke-width="3"/>',
    'whale': '<path d="M-48 6Q-34 -26 6 -22Q32 -18 36 2Q46 0 52 -18Q58 6 38 16Q24 34 -12 32Q-44 28 -48 6Z"/><circle cx="-28" cy="4" r="4" fill="{c}"/><path d="M-14 -28Q-22 -44 -32 -38M-14 -28Q-8 -46 2 -40" fill="none" stroke="currentColor" stroke-width="4"/>',
    'octopus': '<path d="M-24 0Q-28 -42 0 -42Q28 -42 24 0Q20 8 36 24L26 28Q12 14 12 30L16 42H4L0 18L-4 42H-16L-12 30Q-12 14 -26 28L-36 24Q-20 8 -24 0Z"/><circle cx="-9" cy="-14" r="4" fill="{c}"/><circle cx="9" cy="-14" r="4" fill="{c}"/>',
    'rabbit': '<path d="M-22 8Q-22 -10 -10 -12Q-28 -42 -14 -46Q0 -42 -2 -14H2Q0 -42 14 -46Q28 -42 10 -12Q22 -10 22 8Q22 36 0 36Q-22 36 -22 8Z"/><circle cx="-8" cy="6" r="3" fill="{c}"/><circle cx="8" cy="6" r="3" fill="{c}"/><path d="M-4 16H4L0 21Z" fill="{c}"/>',
    'cat': '<path d="M-32 -38L-12 -24H12L32 -38V4Q32 34 0 34Q-32 34 -32 4Z"/><path d="M-20 -4Q-12 -12 -5 -4Q-12 2 -20 -4ZM20 -4Q12 -12 5 -4Q12 2 20 -4ZM-4 10H4L0 15Z" fill="{c}"/>',
    'bird': '<path d="M-50 -14Q-22 -34 0 -4Q22 -34 50 -14Q24 -16 6 16L0 28L-6 16Q-24 -16 -50 -14Z"/>',
    'duck': '<path d="M-44 -6L-26 -12Q-24 -32 -8 -32Q10 -30 6 -8Q24 -14 44 -4Q38 30 4 30Q-20 30 -18 4L-26 0Z"/><circle cx="-10" cy="-19" r="3" fill="{c}"/>',
    'spider': '<circle cy="10" r="17"/><circle cy="-13" r="10"/><path d="M-14 4Q-34 -14 -40 6M-16 12Q-36 8 -42 28M-12 22Q-24 24 -28 42M14 4Q34 -14 40 6M16 12Q36 8 42 28M12 22Q24 24 28 42" fill="none" stroke="currentColor" stroke-width="5"/>',
    'crown': '<path d="M-40 26L-46 -22L-20 0L0 -36L20 0L46 -22L40 26ZM-38 32H38V40H-38Z"/><circle cx="-14" cy="16" r="4" fill="{c}"/><circle cy="14" r="5" fill="{c}"/><circle cx="14" cy="16" r="4" fill="{c}"/>',
    'hands': '<g><path d="M0 -8Q-15 -22 -7 -40Q0 -47 7 -40Q15 -22 0 -8Z"/><path d="M0 -8Q-15 -22 -7 -40Q0 -47 7 -40Q15 -22 0 -8Z" transform="rotate(72)"/><path d="M0 -8Q-15 -22 -7 -40Q0 -47 7 -40Q15 -22 0 -8Z" transform="rotate(144)"/><path d="M0 -8Q-15 -22 -7 -40Q0 -47 7 -40Q15 -22 0 -8Z" transform="rotate(216)"/><path d="M0 -8Q-15 -22 -7 -40Q0 -47 7 -40Q15 -22 0 -8Z" transform="rotate(288)"/></g><circle r="9" fill="{c}"/><circle r="5"/>',
    'tree': '<path d="M-6 8H6L10 44H-10ZM0 -46Q18 -44 20 -28Q38 -22 32 -4Q26 14 0 12Q-26 14 -32 -4Q-38 -22 -20 -28Q-18 -44 0 -46Z"/>',
    'orange': '<circle cy="8" r="30"/><path d="M0 -22Q4 -40 26 -40Q24 -22 0 -22Z"/><path d="M-14 0H-13M4 -8H5M12 10H13M-6 18H-5" stroke="{c}" stroke-width="5" stroke-linecap="round"/>',
    'candy': '<circle r="21"/><path d="M-20 -8L-46 -22L-40 0L-46 22L-20 8ZM20 -8L46 -22L40 0L46 22L20 8Z"/><path d="M-12 -12Q8 -4 -4 16M6 -18Q22 0 10 14" fill="none" stroke="{c}" stroke-width="5"/>',
    'cake': '<path d="M-36 0Q0 -14 36 0V34H-36ZM-3 -34H3V-10H-3ZM0 -48Q8 -40 0 -34Q-8 -40 0 -48Z"/><path d="M-36 8Q-27 20 -18 8Q-9 20 0 8Q9 20 18 8Q27 20 36 8" fill="none" stroke="{c}" stroke-width="5"/>',
    'donut': '<circle r="40"/><circle r="15" fill="{c}"/><path d="M-26 -12L-20 -18M14 -26L22 -22M24 12L18 20M-18 22L-10 26M-2 -29H5" stroke="{c}" stroke-width="5"/>',
    'mirror': '<ellipse cy="-10" rx="27" ry="33"/><ellipse cy="-10" rx="19" ry="25" fill="{c}"/><path d="M-5 22H5V44H-5ZM-10 -22L6 -30M-10 -8L12 -20" stroke="currentColor" stroke-width="3"/>',
    'book': '<path d="M0 -26Q-22 -38 -46 -30V28Q-22 20 0 32Q22 20 46 28V-30Q22 -38 0 -26Z"/><path d="M0 -24V30M-36 -16Q-20 -20 -10 -14M-36 -2Q-20 -6 -10 0M36 -16Q20 -20 10 -14M36 -2Q20 -6 10 0" fill="none" stroke="{c}" stroke-width="4"/>',
    'glasses': '<circle cx="-24" cy="4" r="18" fill="none" stroke="currentColor" stroke-width="8"/><circle cx="24" cy="4" r="18" fill="none" stroke="currentColor" stroke-width="8"/><path d="M-6 2Q0 -6 6 2M-41 -2L-48 -20M41 -2L48 -20" fill="none" stroke="currentColor" stroke-width="7"/>',
    'flask': '<path d="M-12 -44H12V-36H8V-12L36 32Q36 42 26 42H-26Q-36 42 -36 32L-8 -12V-36H-12Z"/><path d="M-18 14H18L28 32H-28Z" fill="{c}"/><circle cx="-6" cy="24" r="4"/><circle cx="8" cy="21" r="3"/>',
    'gear': '<path d="M-7 -44H7L9 -32L20 -27L30 -35L39 -25L31 -16L35 -6L46 -4V8L35 11L30 21L37 31L27 40L18 32L8 36L6 46H-6L-8 36L-18 32L-27 40L-37 31L-30 21L-35 11L-46 8V-4L-35 -6L-31 -16L-39 -25L-30 -35L-20 -27L-9 -32Z"/><circle r="14" fill="{c}"/>',
    'star': '<path d="M0 -44L12 -14L44 -13L19 7L28 38L0 20L-28 38L-19 7L-44 -13L-12 -14Z"/>',
    'moon': '<path d="M12 -42Q-20 -26 -14 6Q-8 34 26 36Q-10 54 -34 22Q-50 -22 12 -42Z"/><circle cx="24" cy="-14" r="4"/><circle cx="32" cy="8" r="3"/>',
    'sun': '<circle r="21"/><path d="M-4 -46H4V-28H-4ZM-4 28H4V46H-4ZM-46 -4H-28V4H-46ZM28 -4H46V4H28ZM-36 -31L-31 -36L-18 -23L-23 -18ZM31 -36L36 -31L23 -18L18 -23ZM-36 31L-31 36L-18 23L-23 18ZM31 36L36 31L23 18L18 23Z"/>',
    'anchor': '<path d="M-5 -22H5V26Q24 24 30 8L20 10L36 -10L46 14L38 12Q32 40 0 42Q-32 40 -38 12L-46 14L-36 -10L-20 10L-30 8Q-24 24 -5 26ZM-20 -16H20V-8H-20Z"/><circle cy="-32" r="8" fill="none" stroke="currentColor" stroke-width="6"/>',
    'scales': '<path d="M-3 -42H3V34H-3ZM-22 34H22V42H-22ZM-38 -30H38V-24H-38Z"/><path d="M-36 -26L-48 4H-22ZM36 -26L48 4H22Z" fill="none" stroke="currentColor" stroke-width="3"/><path d="M-50 4H-20Q-24 18 -35 18Q-46 18 -50 4ZM50 4H20Q24 18 35 18Q46 18 50 4Z"/>',
    'helm': '<circle r="28" fill="none" stroke="currentColor" stroke-width="8"/><circle r="8"/><path d="M-3 -46H3V46H-3ZM-46 -3H46V3H-46Z"/><path d="M-3 -46H3V46H-3ZM-46 -3H46V3H-46Z" transform="rotate(45)"/>',
    'ship': '<path d="M-48 16H48L34 38H-34ZM-3 -44H3V14H-3ZM6 -40Q38 -14 34 8H6ZM-6 -32Q-34 -8 -32 8H-6Z"/>',
    'lionship': '<path d="M-48 18H48L34 40H-34ZM-3 -44H3V14H-3ZM6 -40Q38 -14 34 10H6Z"/><circle cx="-24" cy="-2" r="14"/><circle cx="-24" cy="-2" r="8" fill="{c}"/>',
    'lantern': '<path d="M-18 -26H18L24 22H-24ZM-26 24H26V34H-26ZM-10 -34H10V-28H-10Z"/><path d="M-10 -36Q0 -52 10 -36" fill="none" stroke="currentColor" stroke-width="4"/><path d="M0 -14Q14 4 0 16Q-14 4 0 -14Z" fill="{c}"/>',
    'bomb': '<circle cx="-4" cy="10" r="31"/><path d="M10 -26L20 -16L28 -24L18 -34Z"/><path d="M24 -30Q30 -44 44 -38" fill="none" stroke="currentColor" stroke-width="4"/><path d="M-22 4Q-20 -8 -8 -10" fill="none" stroke="{c}" stroke-width="5"/>',
    'clown': '<path d="M-30 -12Q-52 -22 -44 -40Q-22 -40 -16 -28Q0 -36 16 -28Q22 -40 44 -40Q52 -22 30 -12Q38 36 0 38Q-38 36 -30 -12Z"/><circle cy="4" r="10" fill="{c}"/><path d="M-18 20Q0 34 18 20M-20 -12L-10 -4M-10 -12L-20 -4M20 -12L10 -4M10 -12L20 -4" fill="none" stroke="{c}" stroke-width="4"/>',
    'umbrella': '<path d="M-44 4Q-40 -36 0 -38Q40 -36 44 4Q34 -6 22 4Q12 -6 0 4Q-12 -6 -22 4Q-34 -6 -44 4ZM-3 -46H3V-36H-3Z"/><path d="M0 4V34Q0 42 9 42Q17 41 16 32" fill="none" stroke="currentColor" stroke-width="5"/>',
    'note': '<path d="M-14 -36L34 -46V20Q34 34 18 34Q4 32 8 20Q14 10 26 14V-26L-6 -19V30Q-6 44 -22 44Q-36 42 -32 30Q-26 20 -14 24Z"/>',
    'mask': '<path d="M-38 -30Q0 -46 38 -30Q42 16 0 42Q-42 16 -38 -30Z"/><path d="M-26 -10Q-16 -22 -6 -8Q-16 0 -26 -10ZM26 -10Q16 -22 6 -8Q16 0 26 -10ZM-14 18Q0 28 14 18Q0 22 -14 18Z" fill="{c}"/>',
    'shield': '<path d="M-36 -36Q0 -28 0 -44Q0 -28 36 -36V2Q34 30 0 44Q-34 30 -36 2Z"/><path d="M-26 -24Q0 -20 0 -26V32Q-24 20 -26 0Z" fill="{c}" opacity=".6"/>',
    'key': '<circle cx="-24" r="19" fill="none" stroke="currentColor" stroke-width="9"/><path d="M-6 -5H46V5H40V18H31V5H24V14H15V5H-6Z"/>',
    'coin': '<circle r="40"/><circle r="31" fill="none" stroke="{c}" stroke-width="3"/><path d="M-10 -20H6Q18 -18 16 -8Q14 -1 8 0Q19 2 18 12Q16 22 4 22H-10ZM-3 -13V-4H4Q9 -5 9 -9Q8 -13 3 -13ZM-3 4V15H4Q11 14 10 9Q9 4 3 4Z" fill="{c}"/>',
    'cards': '<path d="M-44 -18L-14 -32L10 26L-20 38Z"/><path d="M-14 -40H18V24H-14Z" stroke="{c}" stroke-width="3"/><path d="M14 -34L44 -20L22 38L-6 26Z" stroke="{c}" stroke-width="3"/>',
    'return': '<path d="M-44 -6L-10 -36V-18Q38 -20 42 32Q24 6 -10 10V26Z"/>',
    'rise': '<path d="M0 -44L34 -10H18V8H-18V-10H-34ZM-18 16H18V24H-18ZM-18 32H18V40H-18Z"/>',
    'castle': '<path d="M-44 40V-14H-36V-24H-28V-14H-20V-34H-12V-44H-4V-34H4V-44H12V-34H20V-14H28V-24H36V-14H44V40H10V20Q0 8 -10 20V40Z"/>',
    'island': '<path d="M-50 36Q0 12 50 36ZM-4 26Q-2 0 8 -18L14 -15Q8 4 8 26ZM10 -18Q-12 -38 -30 -14Q-8 -26 10 -16Q30 -44 46 -12Q28 -28 10 -16Q18 4 2 10Q10 -4 10 -18Z"/>',
    'gate': '<path d="M-46 -34Q0 -24 46 -34V-24H34V42H22V-22H-22V42H-34V-24H-46ZM-28 -10H28V-4H-28Z"/>',
    'mountain': '<path d="M-50 38L-14 -36L6 0L18 -18L50 38Z"/><path d="M-14 -36L-26 -12L-16 -16L-8 -8L-2 -14Z" fill="{c}"/>',
    'sake': '<path d="M-12 -44H12V-34H7V-20Q28 -10 28 12V42H-28V12Q-28 -10 -7 -20V-34H-12Z"/><path d="M-18 8H18V28H-18Z" fill="{c}"/>',
    'cola': '<path d="M-20 -36H20L15 42H-15ZM-24 -42H24V-34H-24Z"/><path d="M0 -14L5 -2L18 -1L8 7L11 19L0 12L-11 19L-8 7L-18 -1L-5 -2Z" fill="{c}"/>',
    'scythe': '<path d="M-20 44L14 -40L21 -37L-13 46ZM18 -42Q-24 -48 -44 -12Q-14 -26 12 -22Z"/>',
    'jewel': '<path d="M-24 -30H24L44 -6L0 40L-44 -6Z"/><path d="M-44 -6H44M-24 -30L-12 -6L0 40M24 -30L12 -6L0 40" fill="none" stroke="{c}" stroke-width="3"/>',
    'eye': '<path d="M-48 0Q0 -44 48 0Q0 44 -48 0Z"/><circle r="17" fill="{c}"/><circle r="8"/>',
    'horns': '<path d="M-20 12Q-50 0 -44 -42Q-34 -14 -12 -14H12Q34 -14 44 -42Q50 0 20 12Q22 40 0 42Q-22 40 -20 12Z"/><path d="M-12 8L-3 13M12 8L3 13" stroke="{c}" stroke-width="5"/>',
    'dice': '<path d="M-32 -18L0 -38L32 -18V20L0 40L-32 20Z"/><path d="M-32 -18L0 0L32 -18M0 0V40" fill="none" stroke="{c}" stroke-width="3"/><circle cy="-19" r="4" fill="{c}"/><circle cx="-16" cy="13" r="4" fill="{c}"/><circle cx="12" cy="8" r="4" fill="{c}"/><circle cx="20" cy="20" r="4" fill="{c}"/>',
    'door': '<path d="M-26 -42H26V42H-26Z"/><path d="M-17 -33H17V-4H-17ZM-17 5H17V33H-17Z" fill="{c}" opacity=".7"/><circle cx="18" cy="1" r="4" fill="{c}"/>',
}
# Who carries what. The rest take an emblem from what their card says (guess).
NAMED = {
    'Monkey.D.Luffy': 'strawhat', 'Roronoa Zoro': 'threeswords', 'Zoro-Juurou': 'threeswords', 'Sanji': 'flame', 'Nami': 'orange', 'O-Nami': 'orange', 'Usopp': 'slingshot',
    'Tony Tony.Chopper': 'antlers', 'Nico Robin': 'hands', 'Franky': 'cola', 'Brook': 'violin', 'Jinbe': 'wave', 'Trafalgar Law': 'scalpel',
    'Portgas.D.Ace': 'sun', 'Sabo': 'dragon', 'Shanks': 'katana', 'Yamato': 'club', 'Jewelry Bonney': 'donut', 'Buggy': 'clown', 'Crocodile': 'hook',
    'Boa Hancock': 'heartarrow', 'Donquixote Doflamingo': 'strings', 'Donquixote Rosinante': 'heart', 'Monkey.D.Garp': 'fist', 'Edward.Newgate': 'crown', 'Uta': 'note',
    'Kaido': 'horns', 'Dracule Mihawk': 'greatsword', 'Charlotte Pudding': 'eye', 'Koby': 'glasses', 'Koala': 'bird', 'Perona': 'umbrella',
    'Eustass"Captain"Kid': 'gear', 'Emporio.Ivankov': 'mask', 'Kouzuki Oden': 'swords', 'Charlotte Linlin': 'cake', 'Marco': 'phoenix', 'Gecko Moria': 'scythe',
    'Smoker': 'cloud', 'Marshall.D.Teach': 'eclipse', 'Shirahoshi': 'tail', 'Nefeltari Vivi': 'jewel', 'Karoo': 'duck', 'Sengoku': 'scales', 'Bartholomew Kuma': 'paw',
    'X.Drake': 'axe', 'Charlotte Katakuri': 'trident', 'Tashigi': 'rapier', 'Rob Lucci': 'cat', 'Bartolomeo': 'shield', 'Kuzan': 'snow', 'Sakazuki': 'magma', 'Borsalino': 'burst',
    'Izo': 'pistol', 'Scratchmen Apoo': 'note', 'Arlong': 'sawshark', 'Carrot': 'rabbit', 'Baby 5': 'bomb', 'Basil Hawkins': 'cards', 'Cavendish': 'rapier', 'Alvida': 'club',
    'Charlotte Brulee': 'mirror', 'Black Maria': 'spider', 'King': 'flame', 'Queen': 'flask', 'Jack': 'mountain', 'Killer': 'scythe', 'Heat': 'flame', 'Wire': 'trident', 'Bepo': 'paw',
    'Capone"Gang"Bege': 'castle', 'Laboon': 'whale', 'Nekomamushi': 'cat', 'Inuarashi': 'moon', 'Hatchan': 'octopus', 'Magellan': 'skull', 'Vegapunk': 'flask', 'Caesar Clown': 'flask',
    'Enel': 'bolt', 'Silvers Rayleigh': 'glasses', 'Gol.D.Roger': 'crown', 'Bellamy': 'storm', 'Rebecca': 'shield', 'Foxy': 'mask', 'Krieg': 'cannon', 'Kuro': 'cat',
    'Thousand Sunny': 'lionship', 'Moby Dick': 'whale', 'Going Merry': 'ship', 'Mr.3(Galdino)': 'lantern', 'Mr.2.Bon.Kurei(Bentham)': 'bird', 'Mr.1(Daz.Bonez)': 'greatsword', 'Vista': 'swords'}
# Words in a name, then in the types, then in the text, each with its emblem. The first that fits is taken.
IN_NAME = (('sword|slash|blade|cutlass|oni giri|santoryu', 'swords'), ('thunder|electr|lightning|bolt', 'bolt'), ('fire|flame|hell|jambe|burn', 'flame'), ('ice|snow|frozen|blizzard', 'snow'),
           ('gum-gum|fist|punch|pistol red|gatling', 'fist'), ('beam|ray|laser|light', 'burst'), ('cannon|bomb|explos|blast', 'bomb'), ('gun|shot|bullet|bazooka', 'pistol'),
           ('water|wave|sea|brick', 'wave'), ('storm|tornado|wind|cyclone', 'storm'), ('dragon|draco', 'dragon'), ('snake|serpent', 'snake'), ('spider', 'spider'), ('cat|panther|leopard|tiger', 'cat'),
           ('dog|wolf|bear|lion', 'paw'), ('bird|gull|crow|eagle|falcon', 'bird'), ('duck', 'duck'), ('fish|shark', 'fish'), ('whale', 'whale'), ('love|heart|kiss|mero', 'heart'), ('dead|death|corpse|skull|ghost', 'skull'),
           ('song|music|soul|concert', 'note'), ('castle|palace|fort|tower|dock', 'castle'), ('island|land|kingdom|village|town|city', 'island'), ('gate|judge|door', 'gate'), ('ship|merry|sunny|maxim|ark', 'ship'),
           ('king|queen|emperor|conquer', 'crown'), ('moon', 'moon'), ('sun', 'sun'), ('star', 'star'), ('mochi|cake|candy|sweet|biscuit', 'candy'), ('book|poneglyph|history', 'book'))
IN_TYPES = (('Homies', ('cloud', 'candy', 'sun')), ('Fish-Man', ('fish', 'sawshark', 'octopus')), ('Merfolk', ('tail', 'fish')), ('Minks', ('paw', 'rabbit', 'cat')), ('Animal(?! Kingdom)', ('paw', 'bird', 'snake', 'cat')),
            ('Giant', ('mountain', 'axe', 'club')), ('Celestial Dragons', ('crown', 'jewel')), ('Scientist', ('flask', 'gear')), ('GERMA|Vinsmoke', ('gear', 'bolt', 'star')), ('Kuja|Amazon', ('snake', 'bow')),
            ('Sky Island|Shandian', ('cloud', 'spear', 'bird')), ('Impel Down', ('key', 'trident', 'horns')), ('Big Mom', ('candy', 'cake', 'donut')), ('Music', ('note',)), ('CP\\d', ('mask', 'cat', 'eye')),
            ('Thriller Bark', ('skull', 'scythe')), ('Land of Wano|Kouzuki|Akazaya', ('katana', 'gate', 'moon')), ('Navy|SWORD', ('anchor', 'scales', 'rifle')), ('Alabasta|Baroque', ('hourglass', 'jewel')),
            ('Animal Kingdom|SMILE', ('horns', 'club')), ('Dressrosa', ('shield', 'swords')), ('Water Seven', ('hourglass', 'helm')))
IN_TEXT = (('K\\.O\\.', 'burst'), ('to the owner.s hand|bottom of the owner', 'return'), ('[Dd]raw|Look at', 'cards'), ('DON!!', 'coin'), ('Life', 'lantern'), ('\\+\\d000 power', 'rise'), ('.', 'shield'))
BY_ATTRIBUTE = {'Slash': ('swords', 'katana', 'greatsword', 'rapier', 'axe'), 'Strike': ('fist', 'club', 'horns', 'mountain'), 'Ranged': ('pistol', 'rifle', 'bow', 'cannon'),
                'Special': ('storm', 'eclipse', 'star', 'bolt', 'eye', 'flame', 'mask'), 'Wisdom': ('book', 'glasses', 'scales', 'key', 'sake')}
MARKS = ('anchor', 'star', 'helm', 'moon', 'sun', 'jewel', 'coin', 'heart', 'bolt', 'crown', 'dice', 'bird', 'flame', 'key', 'lantern', 'snow', 'shield', 'note', 'fish', 'skull')
# The field of each color: its deep and its light tone.
FIELDS = {'red': ('#6e1f22', '#b8443a'), 'green': ('#0f4a36', '#2f8a63'), 'blue': ('#123f70', '#3a7fb8'), 'purple': ('#40275f', '#7e57a6'), 'black': ('#1b1f2b', '#4d566b'), 'yellow': ('#76500f', '#c79a34')}


############### Choosing

def guess(record: dict[str, Any], dice: random.Random) -> str:
    """An emblem from a card's name, types, text and attribute, in that order."""
    name, types, text = record.get('name') or '', ' / '.join(record.get('types') or []), record.get('effect') or ''
    for words, glyph in IN_NAME:
        if re.search(r'\b(' + words + ')', name, re.IGNORECASE):
            return glyph
    if record.get('category') == 'event':
        return next((glyph for words, glyph in IN_TEXT if re.search(words, text)), 'star')
    if record.get('category') == 'stage':
        return dice.choice(('castle', 'island', 'gate', 'door'))
    fits = [glyph for words, glyphs in IN_TYPES if re.search(words, types) for glyph in glyphs]
    fits += [glyph for attribute in record.get('attributes') or [] for glyph in BY_ATTRIBUTE.get(attribute, ())]
    return dice.choice(fits or list(MARKS))


def chosen(number: str, record: dict[str, Any]) -> tuple[str, str]:
    """The emblem, the same for every card of one name, and the small mark, which differs between them."""
    name = record.get('name') or number
    own = random.Random('emblem '+(number if record.get('category') == 'event' else name))
    glyph = NAMED.get(name) or guess(record, own)
    marks = [mark for mark in MARKS if mark != glyph]
    return glyph, marks[random.Random('mark '+number).randrange(len(marks))]


############### Drawing

def pattern(kind: int, light: str) -> str:
    """The field behind the emblem, in one of eight cuts."""
    line = f'fill="none" stroke="{light}" stroke-width="2" opacity=".5"'
    cuts = (
        ''.join(f'<path d="M150 173L{x} 122H{x+24}Z" fill="{light}" opacity=".35"/>' for x in range(-10, 300, 48))
        + ''.join(f'<path d="M150 173L{x} 224H{x+24}Z" fill="{light}" opacity=".35"/>' for x in range(14, 300, 48)),
        ''.join(f'<path d="M8 {y}Q32 {y-9} 56 {y}T104 {y}T152 {y}T200 {y}T248 {y}T296 {y}" {line}/>' for y in range(134, 226, 15)),
        ''.join(f'<path d="M{x} 224L{x+60} 122H{x+82}L{x+22} 224Z" fill="{light}" opacity=".3"/>' for x in range(-60, 292, 44)),
        ''.join(f'<circle cx="150" cy="173" r="{r}" {line}/>' for r in range(30, 160, 17)),
        ''.join(f'<path d="M{x} 224L{x+24} 200L{x+48} 224M{x} 190L{x+24} 166L{x+48} 190M{x} 156L{x+24} 132L{x+48} 156" {line}/>' for x in range(6, 292, 48)),
        f'<path d="M8 122H150V173H292V224H150V173H8Z" fill="{light}" opacity=".3"/>',
        ''.join(f'<circle cx="{x+(y//17%2)*14}" cy="{y}" r="3.5" fill="{light}" opacity=".5"/>' for x in range(20, 292, 28) for y in range(134, 224, 17)),
        f'<path d="M8 224L150 122L292 224Z" fill="{light}" opacity=".3"/><path d="M60 224L150 160L240 224Z" fill="{light}" opacity=".3"/>')
    return cuts[kind % len(cuts)]


def trim(rarity: str | None, gold: bool) -> str:
    """The frame of a face: a plain line for most, finer work the rarer the card is, and gold for one its owner had engraved."""
    ink = '#ffd36e' if gold else '#f1cb86'
    frame = f'<rect x="5" y="5" width="290" height="397" rx="12" fill="none" stroke="{ink}" stroke-width="{6 if gold else 3}"/>'
    if gold or rarity in ('R', 'L', 'SR', 'SEC'):
        frame += f'<rect x="10" y="10" width="280" height="387" rx="8" fill="none" stroke="{ink}" stroke-width="1" opacity=".75"/>'
    corner = ''
    if gold or rarity in ('SR', 'SEC', 'L'):
        corner = '<path d="M10 40Q12 12 40 10L34 17Q19 19 17 34ZM22 30Q23 23 30 22L27 27Z"/>'
    if rarity == 'SEC' or gold:
        corner += '<path d="M10 62Q16 54 12 46M62 10Q54 16 46 12" fill="none" stroke-width="2"/><circle cx="22" cy="22" r="3"/>'
    places = ('translate(0 407) scale(1 -1)', 'translate(300 407) scale(-1 -1)')  # the feet: the head carries cost and power
    return frame+''.join(f'<g transform="{place}" fill="{ink}" stroke="{ink}" stroke-width="0">{corner}</g>' for place in places if corner)


def ring(rarity: str | None) -> str:
    """The setting of the emblem: a rope for a Leader, a double ring for the rarest cards."""
    if rarity == 'L':
        return '<circle cx="150" cy="173" r="49" fill="none" stroke="#f1cb86" stroke-width="4" stroke-dasharray="7 4"/>'
    return '<circle cx="150" cy="173" r="49" fill="none" stroke="#f1cb86" stroke-width="2"/><circle cx="150" cy="173" r="45" fill="none" stroke="#f1cb86"/>' if rarity in ('SR', 'SEC') else ''


def rays(ink: str) -> str:
    """The light behind a Secret Rare: rays from the middle of its picture."""
    return ''.join(f'<path d="M150 173L{150+190*c:.0f} {173+190*s:.0f}L{150+190*c2:.0f} {173+190*s2:.0f}Z" fill="{ink}" opacity=".42"/>'
                   for c, s, c2, s2 in ((1, 0, .97, .26), (.87, .5, .71, .71), (.5, .87, .26, .97), (0, 1, -.26, .97), (-.5, .87, -.71, .71), (-.87, .5, -.97, .26),
                                        (-1, 0, -.97, -.26), (-.87, -.5, -.71, -.71), (-.5, -.87, -.26, -.97), (0, -1, .26, -.97), (.5, -.87, .71, -.71), (.87, -.5, .97, -.26)))


VIEWS = (('Navy|SWORD|Impel Down|CP\\d|World Government|Marine', 'walls'), ('Land of Wano|Kouzuki|Akazaya|Kurozumi|Mountain', 'peaks'), ('Alabasta|Baroque|Sandstorm', 'dunes'),
         ('Big Mom|Homies|Charlotte', 'towers'), ('Sky Island|Shandian|Celestial|Egghead', 'clouds'), ('Animal Kingdom|Thriller Bark|Beasts|SMILE|Zou|Minks|Kuja', 'woods'),
         ('Whitebeard|Blackbeard|Rocks|Red-Haired|Roger|Four Emperors', 'storm'))


def view(number: str, record: dict[str, Any], deep: str, light: str) -> str:
    """The place behind the emblem of a Leader, a Super Rare or a Secret Rare: sky, a low sun or moon, and land or sea in two depths. The crew
    decides which place it is; the hour, the side and the distance differ from card to card."""
    types, dice = ' / '.join(record.get('types') or []), random.Random('view '+number)
    kind = next((name for words, name in VIEWS if re.search(words, types)), 'sea')
    night, turned, low = dice.random() < .5, dice.random() < .5, dice.randrange(0, 12)
    glow, far, near = '#fff1cf' if night else '#ffd36e', light, '#06131d'
    sky = (f'<linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{deep}"/><stop offset="1" stop-color="{light}"/></linearGradient>'
           '<rect x="8" y="122" width="284" height="102" fill="url(#sky)"/>')
    if night:
        sky += ''.join(f'<circle cx="{dice.randrange(14, 288)}" cy="{dice.randrange(126, 176)}" r="{dice.choice((1, 1, 1.6))}" fill="#fff"/>' for _ in range(26))
    sky += f'<circle cx="150" cy="{170+low}" r="66" fill="{glow}" opacity=".16"/><circle cx="150" cy="{170+low}" r="55" fill="{glow}" opacity=".3"/>'
    ship = 'l-26 0 -7 -11h9v-30q15 8 18 24h2v-34q19 10 21 34h13z'
    shapes = {
        'sea': (f'<path d="M8 206Q40 198 76 206T148 206T220 206T292 206V224H8Z" fill="{far}"/>', f'<path d="M{72+low} 211{ship}M{270-low} 206{ship}"/><path d="M8 214Q30 207 54 214T100 214T146 214T192 214T238 214T292 214V224H8Z"/>'),
        'walls': (f'<path d="M8 224V178H20V170H32V178H44V170H56V178H68V224ZM232 224V170H244V162H256V170H268V162H280V170H292V224Z" fill="{far}"/>',
                  '<path d="M8 224V196H18V188H30V196H42V188H54V196H66V188H78V196H222V188H234V196H246V188H258V196H270V188H282V196H292V224ZM24 188V150L34 140L44 150V188ZM252 188V144L262 134L272 144V188Z"/>'),
        'peaks': (f'<path d="M-20 224L62 140L76 154L88 142L170 224ZM150 224L236 146L250 158L262 148L330 224Z" fill="{far}"/><path d="M44 158L62 140L76 154L88 142L104 158L92 154L82 164L70 154L58 164Z" fill="#fff1cf" opacity=".85"/>',
                  '<path d="M8 224V206L40 190L74 208L112 198L150 212L196 196L236 210L268 192L292 204V224Z"/><path d="M228 208V172H222V166H270V172H264V208H258V180H234V208Z"/>'),
        'dunes': (f'<path d="M8 224V200Q60 176 120 200T292 190V224Z" fill="{far}"/><path d="M30 200L62 160L94 200ZM214 196L238 166L262 196Z" fill="{far}"/>',
                  '<path d="M8 224V212Q70 190 150 212T292 208V224ZM258 210V178Q258 170 264 170T270 178V186H274V178H279V192H270V210Z"/>'),
        'towers': (f'<path d="M22 224V172Q22 154 36 154T50 172V224ZM58 224V186Q58 172 69 172T80 186V224ZM222 224V180Q222 164 234 164T246 180V224ZM254 224V166Q254 146 268 146T282 166V224Z" fill="{far}"/>',
                   '<path d="M8 224V208Q22 194 36 208Q50 194 64 208Q78 194 92 208Q106 198 120 210H180Q194 198 208 208Q222 194 236 208Q250 194 264 208Q278 194 292 208V224ZM34 154L36 132L38 154ZM266 146L268 126L270 146Z"/>'),
        'clouds': ('<path d="M8 196Q14 176 34 182Q46 160 68 176Q88 170 92 192H8ZM208 188Q212 168 232 174Q246 152 266 168Q288 164 292 184V196H208Z" fill="#fff1cf" opacity=".55"/>',
                   f'<path d="M8 224V206Q24 190 42 204Q60 186 80 204Q104 194 118 212H182Q196 192 220 204Q238 184 258 204Q278 192 292 208V224Z" fill="{far}"/>'),
        'woods': (f'<path d="M8 224V186L22 150L36 186L48 158L62 188L74 164L90 224ZM210 224L226 160L240 188L252 152L266 186L280 156L292 184V224Z" fill="{far}"/>',
                  '<path d="M8 224V198L18 172L30 200L44 178L58 206L78 216H222L240 204L254 176L268 202L282 170L292 196V224Z"/>'),
        'storm': (f'<path d="M8 122H292V146Q276 160 256 148Q236 164 214 148Q196 158 180 144H120Q104 158 86 148Q64 164 44 148Q24 160 8 146Z" fill="{near}" opacity=".75"/><path d="M62 150L48 178H58L46 204L74 172H62L74 150ZM246 150L236 172H245L234 196L258 168H247L258 150Z" fill="#ffd36e"/>',
                  f'<path d="M8 224V204Q26 188 40 200Q54 212 74 202Q96 190 112 206Q150 216 188 206Q206 190 226 202Q246 212 260 200Q274 188 292 204V224Z"/><path d="M{256-low} 208{ship}"/>')}
    back, front = shapes[kind]
    flip = ' transform="translate(300 0) scale(-1 1)"' if turned else ''
    return sky+f'<g{flip}>{back}<g fill="{near}">{front}</g></g>'


def band(number: str, record: dict[str, Any]) -> str:
    """The picture band of a reading face: x 8 to 292, y 122 to 224."""
    glyph, mark = chosen(number, record)
    colors = [color.lower() for color in record.get('colors') or []]
    deep, light = FIELDS.get(colors[0] if colors else '', ('#17384a', '#3f7386'))
    clip = '<clipPath id="band"><rect x="8" y="122" width="284" height="102"/></clipPath>'
    field = f'<rect x="8" y="122" width="284" height="102" fill="{deep}"/>'
    if len(colors) > 1:
        field += f'<path d="M170 122H292V224H130Z" fill="{FIELDS[colors[1]][0]}"/>'
    kind = random.Random('field '+number).randrange(8)
    def place(name: str, x: float, scale: float, ink: str, more: str = '', y: int = 173) -> str:
        """One glyph on the band."""
        return f'<g transform="translate({x} {y}) scale({scale})" fill="{ink}" color="{ink}" {more}>{GLYPHS[name].replace("{c}", deep)}</g>'
    if record.get('rarity') in ('SR', 'SEC', 'L'):
        shine = f'<g opacity=".55">{rays("#ffd36e")}</g>' if record.get('rarity') == 'SEC' else ''
        return (f'<defs>{clip}</defs><g clip-path="url(#band)">{view(number, record, deep, light)}{shine}<circle cx="150" cy="173" r="46" fill="{deep}" opacity=".9"/>'
                + place(mark, 27, .24, '#f1cb86', y=139)+ring(record.get('rarity'))+place(glyph, 150, .86, '#fff1cf')+'</g>'
                '<path d="M8 122H292M8 224H292" stroke="#f1cb86" stroke-width="2"/>')
    return (f'<defs>{clip}</defs><g clip-path="url(#band)">{field}{pattern(kind, light)}<ellipse cx="150" cy="173" rx="66" ry="54" fill="{deep}" opacity=".72"/>'
            + place(mark, 45, .46, '#f1cb86', 'opacity=".9"')+place(mark, 255, .46, '#f1cb86', 'opacity=".9"')
            + place(glyph, 150, 1.04, '#fff1cf')+'</g>'
            '<path d="M8 122H292M8 224H292" stroke="#f1cb86" stroke-width="2"/>')
