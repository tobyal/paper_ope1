"""GPP uses the same native area intersections as EVI."""
from aggregate_evi import aggregate,targets_from_attributes

def aggregate_gpp(values,valid,weights,targets):
    frame=aggregate(values,valid,weights,targets,'gpp')
    frame['units']='kg C / m2 / composite period'
    return frame
