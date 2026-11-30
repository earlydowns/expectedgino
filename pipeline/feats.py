import numpy as np, pandas as pd
SHOTEV={'shot-on-goal','goal','missed-shot','blocked-shot'}
STYPES=['wrist','snap','slap','tip-in','backhand','deflected','wrap-around','bat','poke','between-legs','cradle']
def build(df):
    X=pd.DataFrame(index=df.index)
    d=df.dist.clip(0,100); a=df.ang.clip(0,90)
    X['dist']=d; X['logdist']=np.log1p(d); X['ang']=a; X['ang2']=a**2/100; X['distang']=d*a/100
    X['behind']=(df.ang>90).astype(int)
    for lo,hi in [(0,8),(8,14),(14,20),(20,28),(28,40),(40,60)]:
        X[f'd{lo}_{hi}']=((d>=lo)&(d<hi)).astype(int)
    X['slot']=((df.x>=69)&(df.y.abs()<=9)).astype(int)
    for s in STYPES[1:]: X['st_'+s]=(df.stype==s).astype(int)
    pe=df.pe.fillna('none'); pdt=df.pdt.fillna(99).clip(0,99); ps=df.psame.fillna(0)
    X['rebound']=((pe.isin(['shot-on-goal']))&(ps==1)&(pdt<=3)).astype(int)
    X['reb_other']=((pe.isin(['missed-shot','blocked-shot']))&(pdt<=3)).astype(int)
    X['reb_ang']=X.rebound*((df.ang-df.ang.shift(0)).abs()*0)
    X['reb_dist']=X.rebound*df.pdist.fillna(0).clip(0,100)/10
    X=X.drop(columns=['reb_ang'])
    X['rush']=((pdt<=4)&(df.pdist.notna())&(df.x - df.pdist.fillna(0) < 25)&(~X.rebound.astype(bool))).astype(int)
    X['quick_fo']=((pe=='faceoff')&(pdt<=3)).astype(int)
    X['quick_to']=((pe.isin(['takeaway','giveaway']))&(pdt<=4)).astype(int)
    X['quick_shot_opp']=((pe.isin(SHOTEV))&(ps==0)&(pdt<=4)).astype(int)
    X['speed']=(df.pdist.fillna(0)/(pdt.replace(0,1))).clip(0,100)/10*(pdt<=10)
    X['pp']=(df.own_sk>df.opp_sk).astype(int); X['pp2']=((df.own_sk-df.opp_sk)>=2).astype(int)
    X['sh']=(df.own_sk<df.opp_sk).astype(int); X['ownEN']=(df.own_g==0).astype(int)
    X['three']=((df.own_sk==3)&(df.opp_sk==3)).astype(int)
    return X
def train_mask(df):
    return df.ev.isin(['goal','shot-on-goal','missed-shot']) & (df.opp_g==1) & (df.own_sk>=3) & (df.opp_sk>=3)
