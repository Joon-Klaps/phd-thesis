"""The imported icons with their palette mapping, shared by the three alternatives."""
import figlib as F

HAIR = "#2B2420"

# DBCLS scenes: skin and hair recoloured for the setting, health workers in sage, patients in ochre
_people = {
    "#efd9c7": F.SKIN, "#f2dfd1": F.SKIN, "#e7d7c5": F.SKIN, "#ebddcf": F.SKIN,
    "#563d30": HAIR, "#77473c": HAIR, "#513f34": HAIR,
}


def blood_draw():
    return F.Icon("dbcls_blood_draw", overrides={**_people, "#868774": F.LILAC, "#999188": F.LILAC_PALE,
                                                 "#af5b5b": F.TERRA, "#3d7fc1": F.CHAR})


def ward():
    return F.Icon("dbcls_ward_drip", overrides={**_people, "#848574": F.LILAC, "#948f86": F.LILAC_PALE,
                                                "#d7e9f7": F.WHITE, "#8ea7b7": "#DDDDDD"})


def consultation():
    return F.Icon("dbcls_consultation", overrides={**_people, "#848574": "#8C8C8C", "#9c9c9c": F.LILAC,
                                                   "#948f86": F.LILAC,                                             # the doctor's shirt
                                                   "#ededed": F.LILAC_PALE, "#e3e3e3": "#CFC8E5",                  # the patient's top
                                                   "#5e5e5e": F.CHAR, "#494949": F.LILAC_DEEP, "#544d47": HAIR, "#39332e": F.INK})
