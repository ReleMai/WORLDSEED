from dataclasses import dataclass
from worldseed.core.coords import WorldPos

@dataclass(frozen=True, slots=True)
class HexTravelCommand:
    """Attempt one neighboring surface hex, identified by axial coordinates."""
    actor: int
    q: int
    r: int

@dataclass(frozen=True, slots=True)
class EnterInteriorCommand: actor:int; door_uid:str
@dataclass(frozen=True, slots=True)
class ExitInteriorCommand: actor:int

@dataclass(frozen=True, slots=True)
class ShipCommand:
    actor: int
    ship_uid: str
    action: str

@dataclass(frozen=True, slots=True)
class MoveFurnitureCommand: actor:int; furniture_uid:str; x:int; y:int
@dataclass(frozen=True, slots=True)
class UseInteriorFurnitureCommand:
    actor: int
    furniture_uid: str
    action: str = ""
    vessel: str = ""
    # Live pulls append elapsed time since the first cut to each legacy contact.
    contacts: tuple[tuple[int,int,int,int,int] | tuple[int,int,int,int,int,int], ...] = ()
@dataclass(frozen=True, slots=True)
class SmithCommand:
    actor: int
    uid: str
    action: str
    item: str = ""
    payload: tuple[int,...] = ()

@dataclass(frozen=True, slots=True)
class UseInteriorStairsCommand: actor:int; stair_uid:str

@dataclass(frozen=True, slots=True)
class IntroduceNPCCommand: actor:int; npc_uid:str

@dataclass(frozen=True, slots=True)
class ConverseCommand:
    actor: int
    npc_uid: str
    subject: str
    item_id: str = ''
    copper: int = 0
    amount: int = 1
    container_uid: str | None = None

@dataclass(frozen=True, slots=True)
class AskHomeCommand: actor:int; npc_uid:str

@dataclass(frozen=True, slots=True)
class InvestigateFurnitureCommand: actor:int; furniture_uid:str

@dataclass(frozen=True, slots=True)
class CompanionCommand:
    actor: int
    npc_uid: str
    dismiss: bool = False

@dataclass(frozen=True, slots=True)
class MartialLessonCommand:
    actor: int
    npc_uid: str
    student_uid: str
    weapon_class: str

@dataclass(frozen=True, slots=True)
class LessonCommand:
    actor: int
    npc_uid: str
    lesson: str

@dataclass(frozen=True,slots=True)
class MoveCommand: actor:int; dx:int; dy:int
@dataclass(frozen=True,slots=True)
class VerticalMoveCommand: actor:int; dz:int
@dataclass(frozen=True,slots=True)
class GatherCommand: actor:int; dx:int=0; dy:int=0
@dataclass(frozen=True,slots=True)
class FishingCommand: actor:int; dx:int=0; dy:int=0; method:str="hand"; bait_id:str=""

@dataclass(frozen=True,slots=True)
class ExcavateShaftCommand: actor:int
@dataclass(frozen=True,slots=True)
class SurveyMineCommand: actor:int
@dataclass(frozen=True,slots=True)
class BailShaftCommand: actor:int
@dataclass(frozen=True,slots=True)
class MinePumpCommand:
    actor: int
    x: int
    y: int
    operation: str
    direction: int = -1
    channel: bool = False

@dataclass(frozen=True,slots=True)
class WaitCommand: actor:int; minutes:int=10
@dataclass(frozen=True,slots=True)
class CraftCommand: actor:int; recipe_id:str; material_preference:str="auto"; batches:int=1
@dataclass(frozen=True,slots=True)
class SpendTalentCommand: actor:int; talent_id:str
@dataclass(frozen=True,slots=True)
class SpendAttributeCommand:
    actor:int
    attribute:str
    allocation:tuple[tuple[str,int],...]=()
@dataclass(frozen=True,slots=True)
class StartSalvageCommand: actor:int; item_id:str; book_uid:str=""
@dataclass(frozen=True,slots=True)
class StartSalvageGameCommand: actor:int; item_id:str; book_uid:str=""
@dataclass(frozen=True,slots=True)
class SalvagePerkCommand: actor:int; perk_id:str
@dataclass(frozen=True,slots=True)
class ResetSalvagePerksCommand: actor:int
@dataclass(frozen=True,slots=True)
class ResearchSalvageDossierCommand: actor:int; station_id:str
@dataclass(frozen=True,slots=True)
class SalvageActionCommand: actor:int; choice_id:str
@dataclass(frozen=True,slots=True)
class SalvageCommand: actor:int; item_id:str; count:int=1; book_uid:str=""; finish:bool=False
QuickSalvageCommand = SalvageCommand  # saved work queue / caller compatibility
@dataclass(frozen=True)
class SalvageAllCommand:
    actor:int
    excluded:tuple[str,...]=("core:book",)
    confirmed:tuple[str,...]=()
@dataclass(frozen=True,slots=True)
class WorkQueueCommand:
    actor: int
    operation: str
    kind: str = ""
    source_id: str = ""
    count: int = 1
    preference: str = "auto"
    index: int = -1
@dataclass(frozen=True,slots=True)
class DiscoveryPotCommand: actor:int; items:tuple[str,...]; station_id:str=""
@dataclass(frozen=True,slots=True)
class ComponentCraftCommand: actor:int; design_id:str; choices:dict[str,str]
@dataclass(frozen=True,slots=True)
class ExperimentRecipeCommand: actor:int; recipe_id:str
@dataclass(frozen=True,slots=True)
class BuildCommand: actor:int; structure_id:str; dx:int=0; dy:int=0
@dataclass(frozen=True,slots=True)
class TendFireCommand:
    actor: int
    operation: str
    x: int = 0
    y: int = 0
    z: int = 0

@dataclass(frozen=True,slots=True)
class DismantleCommand: actor:int; dx:int=0; dy:int=0
@dataclass(frozen=True,slots=True)
class PickupCommand: actor:int; dx:int=0; dy:int=0; item_id:str=''; interior_pile_uid:str=''
@dataclass(frozen=True,slots=True)
class DropCommand: actor:int; item_id:str; amount:int=1; book_uid:str=""
@dataclass(frozen=True,slots=True)
class EatCommand: actor:int; item_id:str

@dataclass(frozen=True,slots=True)
class YardSupplyCommand: actor:int; target:WorldPos; piece_id:str
@dataclass(frozen=True,slots=True)
class CharcoalCommand: actor:int; target:WorldPos; action:str
@dataclass(frozen=True,slots=True)
class DrinkCommand: actor:int; target:WorldPos|None=None
@dataclass(frozen=True,slots=True)
class CollectWaterCommand: actor:int; target:WorldPos|None=None
@dataclass(frozen=True,slots=True)
class CookMealCommand: actor:int; method_id:str; ingredients:tuple[str,...]
@dataclass(frozen=True,slots=True)
class EatMealCommand: actor:int; meal_uid:str
@dataclass(frozen=True,slots=True)
class ProcessCarcassCommand: actor:int; carcass_uid:str; action:str
@dataclass(frozen=True,slots=True)
class StartProcessingCommand: actor:int; process_id:str
@dataclass(frozen=True,slots=True)
class RestCommand: actor:int; minutes:int=120
@dataclass(frozen=True,slots=True)
class RangedAttackCommand: actor:int; target_uid:str
@dataclass(frozen=True,slots=True)
class ReadyWeaponCommand: actor:int; item_id:str; artifact_uid:str=""
@dataclass(frozen=True,slots=True)
class ClearReadyWeaponCommand: actor:int
@dataclass(frozen=True,slots=True)
class ProtectStackCommand: actor:int; item_id:str
@dataclass(frozen=True,slots=True)
class BindQuickSlotCommand: actor:int; key:str; item_id:str
@dataclass(frozen=True,slots=True)
class AimCommand: actor:int; target_uid:str; zone:str="center"
@dataclass(frozen=True,slots=True)
class SetHuntingStanceCommand: actor:int; stance:str="normal"
@dataclass(frozen=True,slots=True)
class SearchAnimalHomeCommand: actor:int; home_uid:str
@dataclass(frozen=True,slots=True)
class GuardCommand: actor:int
@dataclass(frozen=True,slots=True)
class DodgeCommand: actor:int
@dataclass(frozen=True,slots=True)
class ParryCommand: actor:int
@dataclass(frozen=True,slots=True)
class BraceCommand: actor:int
@dataclass(frozen=True,slots=True)
class ShieldBashCommand: actor:int; dx:int=0; dy:int=0
@dataclass(frozen=True,slots=True)
class DisengageCommand: actor:int; dx:int=0; dy:int=0
@dataclass(frozen=True,slots=True)
class ArenaSpawnItemCommand: actor:int; item_id:str; amount:int=1
@dataclass(frozen=True,slots=True)
class ArenaSpawnCreatureCommand: actor:int; species_id:str; dx:int=1; dy:int=0
@dataclass(frozen=True,slots=True)
class ArenaSetStatCommand: actor:int; stat_type:str; key:str; value:int
@dataclass(frozen=True,slots=True)
class ArenaInjuryCommand: actor:int; preset:str
@dataclass(frozen=True,slots=True)
class ArenaPresetCommand: actor:int; preset:str
@dataclass(frozen=True,slots=True)
class ArenaClearCommand: actor:int; heal:bool=True
@dataclass(frozen=True,slots=True)
class ArenaIncomingHitCommand: actor:int; attack_kind:str="melee"; damage_type:str="blunt"; damage:int=10; source_dx:int=1; source_dy:int=0; part:str="torso"; defense_mode:str=""

@dataclass(frozen=True,slots=True)
class TillCommand: actor:int
@dataclass(frozen=True,slots=True)
class IrrigateCommand: actor:int
@dataclass(frozen=True,slots=True)
class DigChannelCommand: actor:int
@dataclass(frozen=True,slots=True)
class FillChannelCommand: actor:int
@dataclass(frozen=True,slots=True)
class WeedCommand: actor:int
@dataclass(frozen=True,slots=True)
class TrapVerminCommand: actor:int
@dataclass(frozen=True,slots=True)
class PlantCommand: actor:int; crop_id:str
@dataclass(frozen=True,slots=True)
class HarvestCommand: actor:int
@dataclass(frozen=True,slots=True)
class AttackCommand: actor:int; dx:int=0; dy:int=0; mode:str="standard"
@dataclass(frozen=True, slots=True)
class TacticalCommand:
    actor: int
    target_uid: str
    verb: str = "strike"
    weapon_id: str = ""
    part: str = "chest"
    move: str = "Jab"
    style: str = "Normal"
    exchange_id: str = ""
@dataclass(frozen=True,slots=True)
class ExperimentMagicCommand: actor:int; source:str; form:str
@dataclass(frozen=True,slots=True)
class CastMagicCommand: actor:int; law_uid:str
@dataclass(frozen=True,slots=True)
class RitualCommand: actor:int; ritual_uid:str
@dataclass(frozen=True,slots=True)
class BuyCommand: actor:int; settlement_id:str; item_id:str; amount:int=1; book_uid:str=""
@dataclass(frozen=True,slots=True)
class SellCommand: actor:int; settlement_id:str; item_id:str; amount:int=1; book_uid:str=""
@dataclass(frozen=True,slots=True)
class AskCaravanCommand:
    actor: int
    uid: str
    topic: str

@dataclass(frozen=True,slots=True)
class FreightOrderCommand:
    actor: int
    town_uid: str
    action: str
    item_id: str
    quantity: int
    price: int
    note_uid: str = ""
    train_uid: str = ""

@dataclass(frozen=True,slots=True)
class CaravanTradeCommand:
    actor: int
    uid: str
    item_id: str
    quantity: int
    buy: bool
    unit_price: int

@dataclass(frozen=True, slots=True)
class FrontierCommand:
    actor: int
    uid: str
    action: str
@dataclass(frozen=True,slots=True)
class PlayerJobCommand:
    actor: int
    action: str
    site: str
    foreman: str = ""
    rate: int = 0

@dataclass(frozen=True,slots=True)
class CommissionCommand:
    actor: int
    action: str
    uid: str
    npc_uid: str = ""
@dataclass(frozen=True,slots=True)
class BarterCommand:
    actor:int
    settlement_id:str
    offered_item:str
    offered_amount:int
    requested_item:str
    requested_amount:int
@dataclass(frozen=True,slots=True)
class StealMarketCommand:
    actor:int
    settlement_id:str
    item_id:str
    amount:int=1
    noise:int=0
    via_minigame:bool=False
    market_uid:str=""
@dataclass(frozen=True,slots=True)
class ToggleStealthCommand:
    actor:int
    enabled: bool | None = None

@dataclass(frozen=True,slots=True)
class StartCasingCommand:
    actor:int
    property_id:str

@dataclass(frozen=True,slots=True)
class StopCasingCommand:
    actor:int

@dataclass(frozen=True,slots=True)
class StealContainerCommand:
    actor:int
    container_uid:str
    item_id:str
    amount:int=1
    book_uid:str=""
    noise:int=0
    via_minigame:bool=False
@dataclass(frozen=True,slots=True)
class LockpickDoorCommand:
    actor:int
    door_uid:str
    stops:tuple[int,...]|None=None

@dataclass(frozen=True,slots=True)
class ForceDoorCommand:
    actor:int
    door_uid:str
@dataclass(frozen=True,slots=True)
class LockpickContainerCommand:
    actor:int
    container_uid:str
    stops:tuple[int,...]|None=None

@dataclass(frozen=True,slots=True)
class LockpickCellCommand:
    actor:int
    room_uid:str
    stops:tuple[int,...]

@dataclass(frozen=True,slots=True)
class LockpickBarrierCommand:
    actor:int
    x:int
    y:int
    z:int
    stops:tuple[int,...]


@dataclass(frozen=True,slots=True)
class SetDoorLockCommand:
    actor:int
    door_uid:str
    locked:bool
@dataclass(frozen=True,slots=True)
class SetContainerLockCommand:
    actor:int
    container_uid:str
    locked:bool
@dataclass(frozen=True,slots=True)
class TransferKeyCommand:
    actor:int
    key_uid:str
    to_actor_uid:str
@dataclass(frozen=True,slots=True)
class DuplicateKeyCommand:
    actor:int
    key_uid:str
@dataclass(frozen=True,slots=True)
class ReadBookCommand: actor:int; shelf_uid:str=""; book_uid:str=""; keyword:str=""

@dataclass(frozen=True,slots=True)
class ExamineSignCommand: actor:int; x:int; y:int; z:int=0; language_id:str=""; paper_uid:str=""

@dataclass(frozen=True,slots=True)
class EquipCommand: actor:int; item_id:str; slot:str=''
@dataclass(frozen=True,slots=True)
class UnequipCommand: actor:int; slot:str
@dataclass(frozen=True,slots=True)
class TreatWoundCommand: actor:int; wound_index:int; item_id:str
@dataclass(frozen=True,slots=True)
class StoreCommand: actor:int; item_id:str; amount:int=1; container_uid:str=""; book_uid:str=""
@dataclass(frozen=True,slots=True)
class TakeFromContainerCommand: actor:int; item_id:str; amount:int=1; container_uid:str=""; book_uid:str=""
@dataclass(frozen=True,slots=True)
class MoveContainerCommand: actor:int; container_uid:str; dx:int; dy:int
@dataclass(frozen=True,slots=True)
class DestroyContainerCommand: actor:int; container_uid:str
@dataclass(frozen=True,slots=True)
class FertilizeCommand: actor:int

@dataclass(frozen=True,slots=True)
class TalkCommand: actor:int; dx:int=0; dy:int=0

@dataclass(frozen=True,slots=True)
class UseCrossingCommand:
    actor:int
    crossing_uid:str

@dataclass(frozen=True,slots=True)
class RepairCrossingCommand:
    actor:int
    crossing_uid:str

@dataclass(frozen=True,slots=True)
class PayRoadTollCommand:
    actor:int
    border_post_uid:str

@dataclass(frozen=True,slots=True)
class TreatDiseaseCommand: actor:int


@dataclass(frozen=True,slots=True)
class PlaceBlueprintCommand:
    actor:int
    style_id:str
    x:int
    y:int
    orientation:int=0
    rooms:tuple[tuple[int,int,str],...]|None=None
@dataclass(frozen=True,slots=True)
class ExtendHouseCommand: actor:int; uid:str; rooms:tuple[tuple[int,int,str],...]
@dataclass(frozen=True,slots=True)
class FurnishHomeCommand: actor:int; space_id:str; piece_id:str; x:int; y:int; turns:int=0
@dataclass(frozen=True,slots=True)
class DepositBlueprintCommand: actor:int; uid:str; item_id:str; amount:int=1
@dataclass(frozen=True,slots=True)
class AdvanceBlueprintCommand: actor:int; uid:str
@dataclass(frozen=True,slots=True)
class CancelBlueprintCommand: actor:int; uid:str


@dataclass(frozen=True, slots=True)
class HarborTradeCommand:
    actor: int
    town_id: str
    item_id: str
    quantity: int
    buy: bool
    unit_price: int


@dataclass(frozen=True, slots=True)
class CargoCommand:
    actor: int
    op: str
    uid: str = ""
    target: str = ""
    item: str = ""
    count: int = 1
    x: int = 0
    y: int = 0
