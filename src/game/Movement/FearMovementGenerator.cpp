/*
 *
 */

#include "Creature.h"
#include "CreatureAI.h"
#include "MapManager.h"
#include "FearMovementGenerator.h"
#include "ObjectAccessor.h"
#include "MoveSplineInit.h"
#include "MoveSpline.h"
#include "PathFinder.h"
#include "MoveMap.h"
#include "SpellAuras.h"
#include "Utilities/Random.h"
#include <cmath>
#include <cstring>

static bool HasPendingFearSpeedIncrease(Unit const& owner)
{
    for (Aura const* fearAura : owner.GetAurasByType(SPELL_AURA_MOD_FEAR))
    {
        for (int32 i = 0; i < MAX_EFFECT_INDEX; ++i)
        {
            Aura const* aura = fearAura->GetHolder()->GetAuraByEffectIndex(SpellEffectIndex(i));
            if (!aura || aura->IsApplied() || aura->GetModifier()->m_amount <= 0)
                continue;

            AuraType type = aura->GetModifier()->m_auraname;
            if (type == SPELL_AURA_MOD_INCREASE_SPEED || type == SPELL_AURA_MOD_SPEED_ALWAYS || type == SPELL_AURA_MOD_SPEED_NOT_STACK)
                return true;
        }
    }

    return false;
}

template<class T>
bool FearMovementGenerator<T>::_ownsActiveSpline(T const& owner) const
{
    return _splineId && !owner.movespline->Finalized() && owner.movespline->GetId() == *_splineId &&
        std::strcmp(owner.movespline->GetMovementOrigin(), "FearMovementGenerator") == 0;
}

template<class T>
void FearMovementGenerator<T>::_stopSpline(T& owner)
{
    bool active = _ownsActiveSpline(owner);
    _splineId.reset();
    if (active)
        owner.StopMoving();
}

template<class T>
void FearMovementGenerator<T>::_waitForRetry(T& owner)
{
    _stopSpline(owner);
    owner.ClearUnitState(UNIT_STATE_FLEEING_MOVE);
    _forceUpdate = false;
    i_nextCheckTime.Reset(urand(1000, 1500));
}

template<class T>
float FearMovementGenerator<T>::_getMoveSpeed(T const& owner) const
{
    if (_customSpeed > 0.0f)
        return _customSpeed;

    // Use the movement flags that the fear spline will have, including while it is paused.
    MovementInfo movementInfo = owner.m_movementInfo;
    movementInfo.AddMovementFlag(MOVEFLAG_FORWARD);
    if (_forceWalking)
        movementInfo.AddMovementFlag(MOVEFLAG_WALK_MODE);
    else
        movementInfo.RemoveMovementFlag(MOVEFLAG_WALK_MODE);
    return owner.GetSpeedForMovementInfo(movementInfo);
}

template<class T>
bool FearMovementGenerator<T>::_launchSpline(T& owner, Movement::MoveSplineInit& init, uint32 pauseTime)
{
    float speed = _getMoveSpeed(owner);
    if (!std::isfinite(speed) || speed <= 0.0f)
        return false;

    owner.SetFearCower(false);
    init.SetWalk(_forceWalking);
    if (_customSpeed > 0.0f)
        init.SetVelocity(_customSpeed);

    int32 travelTime = init.Launch();
    if (travelTime <= 0)
        return false;

    _splineId = owner.movespline->GetId();
    _splineSpeed = speed;
    _pauseTime = pauseTime;
    i_nextCheckTime.Reset(travelTime + pauseTime);
    owner.AddUnitState(UNIT_STATE_FLEEING_MOVE);
    _forceUpdate = false;
    return true;
}

template<class T>
void FearMovementGenerator<T>::_updateSplineSpeed(T& owner)
{
    float speed = _getMoveSpeed(owner);
    if (speed == _splineSpeed)
        return;

    if (!std::isfinite(speed) || speed <= 0.0f)
    {
        _waitForRetry(owner);
        return;
    }

    // Keep the remaining route and its planned pause when movement speed changes.
    Movement::MoveSpline const& spline = *owner.movespline;
    Movement::MoveSplineInit init(owner, "FearMovementGenerator");
    Movement::PointsArray& path = init.Path();
    path.push_back(spline.ComputePosition());
    for (int32 i = spline._currentSplineIdx() + 1; i <= spline._Spline().last(); ++i)
        path.push_back(spline.GetPoint(i));

    init.SetTransport(spline.GetTransportGuid());
    if (spline._Spline().mode() == Movement::SplineBase::ModeCatmullrom)
        init.SetFly();

    if (!_launchSpline(owner, init, _pauseTime))
        _waitForRetry(owner);
}

template<class T>
void FearMovementGenerator<T>::_setTargetLocation(T &owner)
{
    // Ignore in case other no reaction state
    if (owner.HasUnitState((UNIT_STAT_CAN_NOT_REACT | UNIT_STAT_CAN_NOT_MOVE | UNIT_STAT_STUNNED | UNIT_STAT_PENDING_STUNNED) & ~UNIT_STAT_FLEEING))
        return;

    if (owner.IsRooted())
        return;

    if (_pointInitDone && !i_initialFleeTime.Passed())
    {
        i_nextCheckTime.Reset(i_initialFleeTime.GetExpiry());
        return;
    }

    float x, y, z;
    if (!_getPoint(owner, x, y, z))
    {
        _waitForRetry(owner);
        return;
    }

    PathFinder path(&owner);
    path.SetTransport(owner.GetTransport());
    path.ExcludeSteepSlopes();
    path.setPathLengthLimit(PATH_LENGTH_LIMIT);
    path.calculate(x, y, z);

    if ((path.getPathType() & PATHFIND_NOPATH) || path.getPath().size() < 2)
    {
        _waitForRetry(owner);
        return;
    }

    // Transport paths contain local offsets and are constrained by the model's navigation mesh.
    if (!owner.GetTransport())
        path.CutPathWithDynamicLoS();
    float pathLength = path.Length();
    if (!std::isfinite(pathLength) || pathLength <= 0.0f)
    {
        _waitForRetry(owner);
        return;
    }

    Movement::MoveSplineInit init(owner, "FearMovementGenerator");
    init.Move(&path);
    uint32 pauseTime = owner.IsCreature() ? urand(NPC_NEXT_CHECK_TIME_LOWER_BOUND, NPC_NEXT_CHECK_TIME_UPPER_BOUND)
        : urand(NEXT_CHECK_TIME_LOWER_BOUND, NEXT_CHECK_TIME_UPPER_BOUND);
    if (!_launchSpline(owner, init, pauseTime))
    {
        _waitForRetry(owner);
        return;
    }

    if (!i_initialFleeTime.Passed())
        _pointInitDone = true;
}

template<class T>
bool FearMovementGenerator<T>::_getPoint(T &owner, float &x, float &y, float &z)
{
    float sourceDist, sourceAngle;
    float targetDist, targetAngle;

    if (!i_initialFleeTime.Passed())
    {
        if (Unit* fright = ObjectAccessor::GetUnit(owner, i_frightGuid))
        {
            sourceDist = fright->GetDistance(&owner);
            if (sourceDist > 0.5f)
                sourceAngle = fright->GetAngle(&owner);
            else
                sourceAngle = frand(0, 2 * M_PI_F);
        }
        else
        {
            sourceDist = 0.0f;
            sourceAngle = frand(0, 2 * M_PI_F);
        }

        targetDist = frand(0.8f, 1.3f) * DEFAULT_INIT_FLEE_DIST;
        targetAngle = sourceAngle + frand(-M_PI_F * INIT_FLEE_ANGLE_MULT, M_PI_F * INIT_FLEE_ANGLE_MULT);
    }
    else
    {
        targetDist = frand(0.6f, 1.2f) * POST_INIT_RADIUS;
        targetAngle = frand(0, 2 * M_PI_F);
    }

    float srcX, srcY, srcZ;
    owner.GetSafePosition(srcX, srcY, srcZ);
    x = srcX + targetDist * cos(targetAngle);
    y = srcY + targetDist * sin(targetAngle);
    z = srcZ;

    if (!MaNGOS::IsValidMapCoord(x, y, z))
        return false;

    GenericTransport* transport = owner.GetTransport();
    Map* map = owner.GetMap();
    bool reached = map->GetWalkHitPosition(transport, srcX, srcY, srcZ, x, y, z, NAV_WATER | NAV_GROUND);
    if (!reached)
    {
        x = srcX;
        y = srcY;
        z = srcZ;
    }

    if (transport && reached)
    {
        // The clamped endpoint is already reachable on the transport. Keep it if randomization fails.
        float randomX = x, randomY = y, randomZ = z;
        if (map->GetWalkRandomPosition(transport, randomX, randomY, randomZ, REACHABLE_RADIUS))
        {
            x = randomX;
            y = randomY;
            z = randomZ;
        }
        return true;
    }

    return map->GetWalkRandomPosition(transport, x, y, z, REACHABLE_RADIUS);
}

template<class T>
void FearMovementGenerator<T>::Initialize(T &owner)
{
    owner.AddUnitState(UNIT_STAT_FLEEING);
    owner.StopMoving();
    owner.ClearUnitState(UNIT_STATE_FLEEING_MOVE);
    owner.UpdateControl();
    _splineId.reset();
    _forceUpdate = false;
    i_nextCheckTime.Reset(0);

    if (owner.GetTypeId() == TYPEID_UNIT)
    {
        owner.SetWalk(_forceWalking, false);
        owner.ClearTarget();
    }

    // Some fear spells apply the movement aura before their speed increase.
    // Let the remaining aura effects finish before building the first spline.
    _initialMovePending = (owner.IsPlayer() || !owner.IsMovedByPlayer()) && !_forceWalking && !_pointInitDone &&
        HasPendingFearSpeedIncrease(owner);

    if (!_initialMovePending)
        _setTargetLocation(owner);
}

template<>
void FearMovementGenerator<Player>::Finalize(Player &owner)
{
    _stopSpline(owner);
    owner.SetFearCower(false);
    owner.ClearUnitState(UNIT_STAT_FLEEING | UNIT_STATE_FLEEING_MOVE);
    owner.UpdateControl();
}

template<>
void FearMovementGenerator<Creature>::Finalize(Creature &owner)
{
    _stopSpline(owner);
    owner.SetFearCower(false);
    owner.SetWalk(!owner.HasUnitState(UNIT_STATE_RUNNING), false);
    owner.ClearUnitState(UNIT_STAT_FLEEING | UNIT_STATE_FLEEING_MOVE);
    owner.UpdateControl();
}

template<class T>
void FearMovementGenerator<T>::Interrupt(T &owner)
{
    _stopSpline(owner);
    owner.SetFearCower(false);
    // flee state still applied while movegen disabled
    owner.ClearUnitState(UNIT_STATE_FLEEING_MOVE);
}

template<class T>
void FearMovementGenerator<T>::Reset(T &owner)
{
    Initialize(owner);
}

template<class T>
bool FearMovementGenerator<T>::Update(T &owner, const uint32 & time_diff)
{
    if (!owner.IsAlive())
        return false;

    if (owner.HasUnitState((UNIT_STAT_CAN_NOT_REACT | UNIT_STAT_CAN_NOT_MOVE | UNIT_STAT_STUNNED | UNIT_STAT_PENDING_STUNNED) & ~UNIT_STAT_FLEEING) || owner.IsRooted())
    {
        owner.ClearUnitState(UNIT_STATE_FLEEING_MOVE);
        return true;
    }

    if (_initialMovePending)
    {
        _initialMovePending = false;
        _setTargetLocation(owner);
        return true;
    }

    if (!_timeInitDone)
    {
        if (Unit* fright = ObjectAccessor::GetUnit(owner, i_frightGuid))
        {
            auto dist = fright->GetDistance(&owner);
            if (dist > MAX_DIST_BYPASS_INIT)
                i_initialFleeTime.Reset(i_initialFleeTime.GetExpiry() * frand(0, 1));

            _timeInitDone = true;
        }
    }

    i_nextCheckTime.Update(time_diff);
    i_initialFleeTime.Update(time_diff);

    if (_forceUpdate)
    {
        _forceUpdate = false;
        if (_ownsActiveSpline(owner))
            _updateSplineSpeed(owner);
    }

    if (owner.movespline->Finalized())
    {
        owner.ClearUnitState(UNIT_STATE_FLEEING_MOVE);
        // A stopped or interrupted spline no longer has a remaining travel time.
        if (_splineId && (owner.movespline->GetId() != *_splineId || owner.movespline->timePassed() < owner.movespline->Duration()))
            i_nextCheckTime.Reset(0);
        _splineId.reset();

        if (i_nextCheckTime.Passed())
            _setTargetLocation(owner);
    }

    return true;
}

template void FearMovementGenerator<Player>::Initialize(Player &);
template void FearMovementGenerator<Creature>::Initialize(Creature &);
template bool FearMovementGenerator<Player>::_getPoint(Player &, float &, float &, float &);
template bool FearMovementGenerator<Creature>::_getPoint(Creature &, float &, float &, float &);
template void FearMovementGenerator<Player>::_setTargetLocation(Player &);
template void FearMovementGenerator<Creature>::_setTargetLocation(Creature &);
template void FearMovementGenerator<Player>::Interrupt(Player &);
template void FearMovementGenerator<Creature>::Interrupt(Creature &);
template void FearMovementGenerator<Player>::Reset(Player &);
template void FearMovementGenerator<Creature>::Reset(Creature &);
template bool FearMovementGenerator<Player>::Update(Player &, const uint32 &);
template bool FearMovementGenerator<Creature>::Update(Creature &, const uint32 &);

void TimedFearMovementGenerator::Initialize(Unit& owner)
{
    ASSERT(owner.GetTypeId() == TYPEID_UNIT);
    _forceWalking = true;
    _customSpeed = ((Creature*)&owner)->GetFleeingSpeed();
    FearMovementGenerator<Creature>::Initialize(*((Creature*)&owner));
}

void TimedFearMovementGenerator::Finalize(Unit &owner)
{
    FearMovementGenerator<Creature>::Finalize(*((Creature*)&owner));

    if (Unit* victim = owner.GetVictim())
    {
        if (owner.IsAlive())
        {
            owner.AttackStop(true);
            ((Creature*)&owner)->AI()->AttackStart(victim);
        }
    }
}

TimedFearMovementGenerator::TimedFearMovementGenerator(ObjectGuid fright, uint32 time) : FearMovementGenerator<Creature>(fright), i_totalFleeTime(time)
{
    i_initialFleeTime.Reset(DEFAULT_INIT_FLEE_TIME + urand(0, time * INIT_FLEE_TIME_RAND_MULT));
}

bool TimedFearMovementGenerator::Update(Unit & owner, const uint32 & time_diff)
{
    if (!owner.IsAlive())
        return false;

    if (owner.HasUnitState((UNIT_STAT_CAN_NOT_REACT | UNIT_STAT_CAN_NOT_MOVE | UNIT_STAT_STUNNED | UNIT_STAT_PENDING_STUNNED) & ~UNIT_STAT_FLEEING))
    {
        owner.ClearUnitState(UNIT_STATE_FLEEING_MOVE);
        return true;
    }

    i_totalFleeTime.Update(time_diff);

    if (i_totalFleeTime.Passed())
        return false;

    return MovementGeneratorMedium< Creature, FearMovementGenerator<Creature> >::Update(owner, time_diff);
}
